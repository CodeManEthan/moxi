# split-check-count B1: build report

## S1: the half is cut after the timed tests are held back

Commit 0a07efc00 (`moxi-dev: a part is cut from what the timed hold leaves`), on
claude/cloud-build-shc-b1 from base f621d796121235551e8f5f9aa79fc283b11cc64b.

**The cause, shown here at the base.** memory's readers (the ten files the readers
session of receipt-half-1.json lists) and notes' readers (three files), run as the check
runs a readers session: `MOXI_TEST_TIMED=hold`, `MOXI_TEST_LEAVE_OUT=browser`,
`-m 'not browser and not slow and not build and not live'`, `MOXI_TEST_PART=K/2`, `-n 2`,
durations to a file of their own. At the base memory read part 1/2: collected 391,
selected 196, ran 191, held 5; part 2/2: collected 391, selected 195, ran 194, held 1.
The same five and one short as the receipts. pluggy runs `trylast` hooks in the order
they were registered, and `_Part` was registered before `_TimedSplit`.

**What changed** (packages/moxi-dev only):

- `testing.py`: `_Part` and `_TimedSplit` are gone as plugins. One plugin,
  `_LastSelection` (registered as `moxi-dev-last-selection`), has one `trylast`
  `pytest_collection_modifyitems` that calls `_split_timed` and then `_cut_part`, in
  that order. So a part's `collected`, `digest` and `selected` leave the held tests
  out, the same in every part and every worker, and each part's `held` names all the
  held tests, not just the ones at its own places. The module doc (Selection: the timed
  variables, `MOXI_TEST_PART`, the `part` entry's `collected`) and the comment at
  registration say this order.
- `check.py`: `empty_half(found, part, held=())` also proves a half empty when nothing
  was collected and nothing selected, the part, digest and `agree` are as before, and the
  run held one timed test or more. It proves nothing from held tests when something was
  collected. `suites` and `ended` pass the run's `durations.load_held` to it, so the
  receipt's `empty` reads true for a session whose every test is timed. The module doc
  (The receipt) says so.
- README.md (A check in two parts) and CHANGELOG.md (Unreleased) say the same.
- `ran` equal to `selected` stays the condition for every session. There is no allowance
  and no list of excused tests.

**Tests**, red at the base (run with the base's testing.py and check.py and the new
tests) and green after:

- `test_kit.py::test_a_part_is_cut_from_what_the_timed_hold_leaves[None]` and `[2]`:
  timed tests at places of both halves, without and with xdist. Red at the base, green.
- `test_kit.py::test_a_part_of_timed_tests_alone_is_cut_from_what_only_keeps[None]` and
  `[2]`: `MOXI_TEST_TIMED=only` under a part. Red at the base, green.
- `test_kit.py::test_a_session_of_timed_tests_alone_proves_an_empty_half_in_each_part[None]`
  and `[2]`: each part exits 5 with collected 0, selected 0, ran 0, held all, and
  `empty_half` true only with the held tests. Red at the base, green.
- `test_check.py::test_exit_5_passes_only_with_a_receipt_that_proves_an_empty_half`: two
  new cases (`0-part4-held4-True`, `0-part5-held5-True`), red at the base, green. The
  four old cases are still green.
- `test_check.py::test_an_empty_half_is_proven_only_by_its_own_part_s_agreed_collection`:
  now also asserts that held tests change nothing where something was collected. Red at
  the base only because the base's `empty_half` takes no `held`. Green.
- `test_check.py::test_an_empty_collection_proves_an_empty_half_only_when_the_hold_took_every_test`:
  eight cases, red at the base (signature), green.

**Runs** (this cloud sandbox, Linux, 4 cores, as a non-root user, all at -n 2):

- moxi-dev whole suite (plain pytest, its own `-m`): 3396 passed, 18 skipped, 195.6 s.
- moxi-dev browser tests in Chromium (`-m browser`): 2 passed, 2.4 s.
- The 29 new and changed tests (they start pytest subprocesses), five times in a row:
  29 passed each time (5.6 s, 25.6 s, 5.4 s, 5.6 s, 5.6 s).
- The done-when proof, on the new code, twice in a row with the same selection as the
  check: memory 1/2 collected 385, selected 193, ran 193, held 6; memory 2/2 collected
  385, selected 192, ran 192, held 6; notes 1/2 collected 56, selected 28, ran 28, held
  1; notes 2/2 collected 56, selected 28, ran 28, held 1. `agree` true everywhere. Both
  runs were the same. 193 + 192 = 385 = 391 − 6.
- `moxi-dev check --only names packages/moxi-dev`: pass. ruff on the four touched .py
  files: pass. `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times, reads, starts pass). `moxi-dev check --only lint`: sync
  pass, lint pass, exit 0.

**Where the order also counts** (the lead note's questions):

- `MOXI_TEST_SHARD` cuts in the kit's `tryfirst` hook, before `-m` and the hold.
  `_ShardCount` is a wrapper that counts after every selection. Neither is touched, and
  a shard runs what it ran.
- `moxi-dev timed` sets `MOXI_TEST_TIMED=only` with no part, so `_cut_part` returns at
  once. It runs what it ran.
- CI's browser jobs (ci.yml and queue.yml, `browser`) set `MOXI_TEST_PART` but not
  `MOXI_TEST_TIMED`, so they hold nothing back. `_split_timed` returns at once and their
  halves are the same as before.
- rounds' cloud_split.py is read and not changed. For a session of timed tests alone
  each part now gives collected 0, the empty-list digest, selected 0, ran 0, exit 5 and
  `empty` true. `coverage` takes that: the same `collected` and `digest`, exit 5 with
  `empty` true, selected equal to the stride of 0, ran equal to selected, and the sum 0
  equal to the collection. No change there was needed.

**What the next slice must know:** none follows. Each part's `held` now lists every held
test, so a check in two halves counts `timed held N` once per half with the whole N.
Before, each half counted only its own places.

## Decisions the scope left open

1. **One hook for both, not a registration order or a wrapper.** Weight: small.
   Registering `_TimedSplit` first would work, but the next reader can undo it by moving
   a line, which is how the bug got in: the comment said the opposite of what pluggy
   does. A `wrapper=True` part would run after every plain hook, but its order against
   `_ShardCount`, also a wrapper, would again hang on registration. Calling both in one
   function body fixes the order in the code itself. This forecloses nothing, though a
   third-party plugin can no longer slip a selection in between the hold and the cut.
2. **The suite pass rule is unchanged.** Weight: small. Under the base, `suites` already
   passed exit 5 as `none` whenever the run held a timed test, with or without a part.
   That is the whole check's rule. The proof the halves need is the receipt's `empty`,
   which now asks for an empty collection plus held tests. I did not tighten `suites`
   under `--part` to need `empty_half` as well: it would be a restriction the scope did
   not ask for, and cloud_split already refuses exit 5 without `empty`. It forecloses
   nothing.
3. **`empty_half` takes `held` as an optional third argument** (default none), so a
   caller that passes no held tests keeps the old proof exactly. Weight: small.
4. **The proof runs used -n 2, not the check's own worker count** (the CPU count, 4 here),
   because the build's one-run rule caps -n at 2. Every worker makes the same cut, and
   the receipts' `agree` checks that. Weight: small. A run at the check's own count is
   listed under owed.

No switch was added, and there is no deploy step.

## The cloud session

- The notes copy was at /home/user/moxi-notes, beside the moxi checkout: 816M, 39086
  files. It was already cloned when the session started, so I can't tell how long the
  clone took. Files I read, all in notes/designs/split-check-count: cloud-prompt-b1.md,
  brief-b1-build-1.md, base-b1-1.md, note-b1.md, scope.md, lead-notes.md, round-note.md,
  slices-b1.txt, and receipt-half-1.json (its sessions, read by script). No file I was
  sent to was missing. There is no design.md: by the brief, scope.md is the whole scope.
  There were no earlier build reports and no earlier commits on the branch.
- What this session could not do that a builder on the lead's computer does:
  - It ran no rounds commands (claim, next, check, merge-target, finish, switch). There
    is no round store here.
  - It had no Windows (mini-2) or macOS (mac-1) machine and no `moxi remote run`.
  - The commit step had no `moxi repo rules` and no Commit-Check trailer. The commits use
    the repo's subject-and-body style, end with [skip ci], and use this place's own
    identity.
  - No commit or module-shaping skill was here. I read CONTRIBUTING.md instead and kept
    to its rules: keyword-only bools, no backticked name that doesn't exist, comments
    that say what is so now, and no new public surface beyond `empty_half`'s new
    optional argument.
  - It ran no Firefox or WebKit runs and no render set. moxi-dev's change touches no
    page.
- What I installed or worked around: `native-tls` for uv in /etc/uv/uv.toml, a `checker`
  user, uv and the CA bundle copied for it, and a safe.directory entry (under 1 min).
  tini from apt (about 20 s). Chromium 1243 linked under the folder names Playwright
  1248 asks for, in /home/checker/.cache/ms-playwright (under 1 min). Commands the
  harness would end past 2 min ran detached with their output in logs under
  /home/checker (no time lost).
- Times (UTC): the first command was at 08:33:15. The slice was pushed at 08:55:08, and
  the last push is this report's commit. Test and check runs took about 14 minutes of the
  wall time: the suite 3.3 min, browser 0.1 min, repeats 0.8 min, readers proofs 3.5 min,
  static check 3 min, lint 2 min, the rest under 1 min.
- Own token count, taken at 08:55:13Z from
  /root/.claude/projects/-home-user/99086971-a192-50fa-8d77-730e91360618.jsonl, each
  assistant message id counted once: input_tokens 115, cache_read_input_tokens 6443959,
  cache_creation_input_tokens 114410, output_tokens 26837, requests 61.

## Hand-in

state: done
left: none
owed:
- Windows proof: `uv run --locked python -m pytest -n 2 packages/moxi-dev/tests/test_kit.py packages/moxi-dev/tests/test_check.py -k "empty_half or empty_collection or timed_hold_leaves or timed_tests_alone or what_only_keeps"`, run from the repository's root on mini-2
- macOS proof: the same command on mac-1
- moxi-dev's whole suite on Windows and macOS: `uv run --locked python -m pytest -n 2` in packages/moxi-dev
- the readers at the check's own worker count: `uv run --locked moxi-dev check --base <base> --part 1/2 --receipt <path>`, then the same with `--part 2/2`, with `ran` equal to `selected` in every session of both receipts
- the scoped cloud check: `moxi rounds check moxi/split-check-count B1 --wait`

The single slice is built in 0a07efc00 and pushed. The memory and notes readers read
`ran` equal to `selected` in both halves, twice in a row. The lead queues the finish.
