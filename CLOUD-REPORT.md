## Fix pass (dw-b20-f1)

Commit `b05d96cb4` on `claude/cloud-build-dw-b20-f1`, on top of `f305a020c` (the first
builder's tip, the same files as `74d2655a05`). No merge: the lead's note says this fix takes
no merge of main, and none was fetched.

- **L1 (major), fixed.** `directories/doctor.py`. The `KIND: held` row's sentence is now "This
  directory kind is not used, because the detail names a setting that cannot stand as it is"
  (several: "settings that cannot stand as they are"), and its words "Change that setting /
  each of those settings with moxi config set directories, or in the kinds file at FILE". That
  is true of a bad path value, an archive overlap and the home-folder archive alike. The
  `kinds` row's sentence is "The directory kinds file holds a value / values that moxi config
  set directories would have refused". Its words now depend on what the code can tell apart:
  every line is a kind holding both a backup command and `backed_up_elsewhere` gives "Unset
  one of the two settings" ("… of each kind the detail names" for several); a mix gives
  "Change each setting the detail names, and for a kind that holds both, unset one of the
  two"; anything else gives "Change the setting / each setting the detail names". All end
  with ", with moxi config set directories or in the kinds file at FILE". "Move the root" is
  gone: for a root clash the setting to change is the root, and the detail names it. The
  module docstring's `kinds` entry now names a bad value and the held reasons as well. The
  detail, state, name and order are unchanged.
  Tests: `test_doctor.py::test_a_bad_path_value_fails_the_kinds_and_held_rows_with_no_word_of_a_clash`
  (a relative root, on both rows) and
  `test_doctor.py::test_the_kinds_row_says_to_unset_one_of_two_settings_only_for_a_kind_with_both`
  (one with both, two with both, a mix) are new. `test_a_hand_edited_clash_fails_the_kinds_row`
  (a root of `~`, nesting roots) and `test_archives.py::test_a_hand_edited_archive_of_home_holds_the_kind`
  (`archives = ["~"]` with several holds, and one archive overlap) have changed. The second one no
  longer pins "clashes", and it now asserts that "clash" is absent. All four fail at
  `f305a020c` (I checked with the source stashed).
- **L2 (minor), fixed.** `machines/doctor.py`: the new `_client_problem(machines=,
  clients=)` picks the sentence by the number of distinct missing clients, `m.ssh[0]`.
  Several clients give "The ssh clients that some recorded machines are reached with are
  not found"; one client for several machines gives "The ssh client that some recorded
  machines are reached with is not found"; one machine keeps its sentence. The words
  ("point each machine …") still follow the number of machines, which is right for them.
  Test: `test_doctor.py::test_several_machines_that_share_one_missing_client_name_one_client`
  (two machines, one missing ssh). It is new and fails at `f305a020c`.
- Short lines and timer words: none of them says "clash" or names the ssh client. They and
  both CHANGELOG entries agree with the new sentences, so they are unchanged. The READMEs'
  "clash" passages describe the set refusal, not these rows, and I left them alone.
- No row was moved under Citations. No switch was added.
- New tip: `b05d96cb4`.

Runs, all on Linux in this cloud sandbox (4 cores), `-n 2`, as a non-root user with a fresh
`mktemp -d /tmp/mx-XXXXXX` temp root that was removed after each run:
- directories, whole suite `packages/directories/tests`: 253 passed, 4 skipped (5.2 s).
  This includes `test_contract.py`.
- machines, whole suite `packages/machines/tests`: 200 passed (16.8 s). This includes
  `test_contract.py`.
- Neither package has browser tests, so there is no `-m browser` run to make.
- `moxi-dev check --static`: exit 0. Every check passed (tags, refs, names, ruff, release,
  pronouns, machine, times, reads, starts), 181 s.
- `moxi-dev check --only lint packages/directories packages/machines`: exit 0 (import
  contracts 2 kept, deptry clean).
- `moxi-dev check --only names` and `ruff check` on both packages: pass.

Decisions: none major. For the `kinds` row I chose to tell the "both" case apart by
structure (`kind.both`), which the code can do. I did not tell a root clash apart from a held
line by its text. For those the words name the setting the detail names, which is true of
each.

Skills: no commit skill and no `moxi repo rules` here. I read CONTRIBUTING.md and the git log
instead. The commit has a short subject, a plain body, no trailers, and `[skip ci]` as its last
line.

## The cloud session

- Notes copy: `/home/user/moxi-notes`, 762M and 36712 files (outside `.git`). It was cloned
  before the session started, so I can't tell how long that took. I read
  `notes/designs/doctor-words/cloud-prompt-dw-b20-f1-fix.md`, `cloud-brief-dw-b20-f1-fix.md`,
  `verify-b20-dw-b20-vb1.md` and the first 120 lines of `b20-build.md` (the row ledger and
  decisions). Every file I was sent to was there. Lead-computer paths the brief names
  (vm-suite.sh, vm-static.sh, mini2-turn.sh, the gate file, comms messages) are not in the copy
  by design, and I went on without them.
- Not possible here: the moxi rounds commands (claim, next, check, merge-target, finish,
  switch); runs on mini-2, mac-1, mini-1 or mac1-vm; the `moxi repo rules` commit step and its
  Commit-Check trailer; the commit and module-shaping skills.
- Installs and workarounds: uv native-tls, the `checker` user, the CA bundle and tini, about 1
  minute together, run in the background while I read. A Playwright symlink was not needed,
  since neither package has browser tests.
- Times (UTC): first command 10:17:20. The fix was pushed at 10:22:23. Tests and checks took
  about 6 of the roughly 16 minutes of wall time, the static check 3 minutes of that. The time
  of the last push is in the final message.
- Tokens: transcript `/root/.claude/projects/-home-user/<session>.jsonl`, at 10:32 UTC: input
  49, cache read 1,941,753, cache creation 65,420, output 14,398, 26 requests.

## Hand-in

state: done
left: none
owed: Windows run of both suites: moxi remote run mini-2 -- uv run --locked python -m pytest -n 2 packages/directories/tests/test_doctor.py packages/directories/tests/test_archives.py, and the same with packages/machines/tests/test_doctor.py
owed: macOS run of the same files: moxi remote run mac-1 -- uv run --locked python -m pytest -n 2 packages/directories/tests/test_doctor.py packages/directories/tests/test_archives.py, and the same with packages/machines/tests/test_doctor.py
owed: moxi rounds check moxi/doctor-words B20 --wait on tip b05d96cb4 (the lead queues it), then finish

Both findings are fixed in one commit, each with tests that fail without the fix. The
`ssh client` words differ by system, so the machines run on Windows is the one that matters.
