## Fix pass (buu-b5-f1)

Start: `00e6cf09e2` on the first builder's branch, the cloud copy of the tip the brief
calls ce4e6bf005. No merge: the cloud prompt forbids fetching or merging main, so main
brought nothing and touched no finding's code. Everything changed is in
`packages/usage`; the interface number stays 24 and the store's step stays 12 (its
column `guess_part` is changed in place to `guess_parts`, since nothing of it has
landed).

Fix commit: `3164c449f` `usage: refuse a guess on a closed opening, and name a part by
several labels`.

- **L1, fixed.** `save_guess` refuses a first guess on an opening that has closed, with
  its result saved or not, with a ValueError (`group ... has closed: a guess is made
  while it is open`), as the module refuses its other wrong calls. `guess_group` gets
  the same refusal through `save_guess`. An opening that already has its guess still
  gives that guess back unchanged, closed or not. New tests:
  `test_a_guess_on_a_closed_opening_is_refused`,
  `test_a_guess_on_an_opening_with_its_result_saved_is_refused`,
  `test_a_guessed_opening_gives_its_guess_back_once_closed`. With the refusal taken out,
  the first two fail; the third pins the behaviour that stays.
- **L2, fixed by the lead's ruling** (lead-notes.md, b5-part-names). One part of a guess
  is a set of label names. `usual_ranges`, `ranges_of` and `guess_group` take `parts`,
  either one name or several. There must be at least one; each is trimmed, a repeat is
  dropped and the names are kept sorted, so their order means nothing. A blank name is
  refused like every other blank text in the module. A part's size in an opening is the
  sum over its names, and an opening with none of them counts 0. `GroupGuess.parts` and
  `UsualRanges.parts` hold the sorted names, saved as JSON in `guess_parts`, and
  `as_dict` gives them as `parts`. Results stay by raw label. The new helper
  `part_names` is in `moxi_usage.usual` only, not in the api. New tests:
  `test_a_part_of_several_names_counts_builds_labelled_either_way` (ten builds labelled
  each way, all in one range),
  `test_a_part_of_several_names_adds_a_builds_runs_under_each`,
  `test_a_parts_names_in_another_order_or_twice_give_the_same_range` (with refusals of
  none and of a blank), and `test_a_guess_is_saved_with_the_names_of_its_part`. With the
  sum taken back to one name, the first two fail.
  **Not done, and why:** the ruling says "the command line takes the option more than
  once", but B5 has no command-line option for a part. `points record` takes only
  REPO and `--json` and shows no part. There was nothing to change, and adding an option
  or a command would build beyond the slice. The JSON of `points record` now holds each
  guess's `parts`. This is for the lead: either a later stage adds the option, or that
  line of the ruling has nothing to apply to.
- **L3, fixed (tests only).** `test_the_newest_40_go_by_landing_not_by_opening` seeds 41
  openings that close in the reverse of the order they opened, the oldest landed being
  above its guess. The range is that of the newest 40 by landing, and the record's share
  is 40 of 40. When the sort key is changed to `opened_at` in both places, the test
  fails. `test_a_rate_is_steady_up_to_exactly_three_times` covers 2.9999, exactly 3 and
  3.0 (steady), then 3.0001 and 5 (not steady). The guess on a closed opening is L1's
  tests. No code change.
- L4 to L6 and M1 to M5 are untouched, as the lead's note says. M1 now reads with the
  ruling: the part the caller names is a set of names.
- Docs: `api.py`'s interface text, the README section and its example, and the
  CHANGELOG line, for `parts` and the refusal.
- No Citations rows moved, and no switch added.

Runs, all on this cloud sandbox (Linux, 4 cores), at `-n 2`:

- `packages/usage/tests/test_usual.py`: 48 passed. That count includes the new tests.
- The whole plain suite of usage, `test_contract.py` included: 3373 passed, 5 skipped,
  in 71 s. Nothing was red, so the base was not compared.
- The browser tests of usage, `-m browser`, in Chromium, in three parts by file:
  80, 83 and 71 passed, so 234 passed and none failed, in 2 min 43 s, 3 min 45 s and
  3 min 46 s.
- `moxi-dev check --only names packages/usage`: pass. `--only lint packages/usage`:
  sync pass, lint pass, exit 0. `ruff check` on the touched files: pass.
- `moxi-dev check --static` at `3164c449f`: refs, names, ruff, release, pronouns, times,
  reads and starts pass. `tags` and `machine` failed only on the first builder's
  CLOUD-REPORT.md, on its parenthesised tags and a sandbox home path. This report
  replaces that file.
  Run again with this report in the tree, `machine` passes and `tags` fails only on
  this report's finding ids, which the brief asks it to name. On the lead's computer
  the report goes into the notes, outside the repo. The code has no tag.
- No test added here waits on time, a process or a socket, so the five repeats do not
  apply.

New tip: the fix commit `3164c449f`, then this report's commit on top.

## The cloud session

- **The notes copy** is the moxi-notes clone beside the moxi checkout: 752M and 36242
  files. I can't tell from here how long the clone took. I read
  `notes/designs/build-usual-usage/cloud-prompt-buu-b5-f1-fix.md` and
  `cloud-brief-buu-b5-f1-fix.md` whole, and `verify-b5-buu-b5-vb1.md` whole. From
  `lead-notes.md` I read the b5-part-names section, and from `b5-build.md` its headings
  and "Decisions the design left open". Every file I was sent to was in the copy.
- **What this session could not do:**
  - The moxi rounds commands (claim, next, check, merge-target, finish, switch): there
    is no round store here.
  - The runs on mini-2, mac-1, mini-1 and mac1-vm, and the moxi remote runs.
  - The commit step's `moxi repo rules` and its Commit-Check trailer. I committed with
  a plain message ending in `[skip ci]`.
  - No skill was here. For names I followed CONTRIBUTING.md: `parts` for the set
    of names, and `part_names` for the read that normalises them.
  - The real report goes to b5-build.md. Here it is this file.
- **What I installed or worked around:**
  - uv's native-tls in /etc/uv/uv.toml, the checker user, uv and the CA bundle copied,
    the checkout handed to checker, and tini from apt: about a minute in all.
  - Chromium 1243 linked under the name 1248 that the repo's Playwright asks for: about
    a minute.
  - A first browser run collected nothing because `--trace off` is pytest's own `--trace`
    flag followed by a path. It cost about two minutes. The parts ran without it.
  - `moxi-dev check` refuses `--package` with `--only`, so the names and lint checks took
    the package path instead.
- **Times (UTC, 2026-12-30):** first command 04:31:01, last push about 04:58:59 (this
  report's push). About 20 minutes of the wall time was test and check runs.
- **Tokens:** this session's transcript, summed once per message id at 04:58:59 UTC:
  input_tokens 115, cache_read_input_tokens 7,483,367, cache_creation_input_tokens
  129,758, output_tokens 32,060, requests 61.

## Hand-in

state: done
left: none
owed: the Windows run on mini-2 of `moxi remote run mini-2 -- uv run --locked python -m pytest packages/usage/tests/test_usual.py packages/usage/tests/test_contract.py`
owed: the macOS run on mac-1 of `moxi remote run mac-1 -- uv run --locked python -m pytest packages/usage/tests/test_usual.py packages/usage/tests/test_contract.py`
owed: usage's browser tests in Firefox and WebKit on the lead's machines, `uv run --locked python -m pytest packages/usage/tests -m browser --browser firefox --browser webkit`
owed: a render set at the tip and a look at the pictures usage's render tests write, on the lead's computer, by its render step (no command for it is in this checkout)
owed: the scoped cloud check, `moxi rounds check moxi/build-usual-usage B5 --wait`, queued by the lead
owed: the re-check of L1, L2 and L3 at the new tip

The fix pass is whole and committed: L1 and L3 are fixed with tests, and L2 is fixed by
the lead's ruling, except for its command-line line, which has no option in B5 to apply
to (see L2 above). Nothing is left uncommitted.
