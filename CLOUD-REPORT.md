# B6 build report: the yes, the owned branch and its removal, and the skip (ci-own-branch), built in a cloud session

Branch `claude/cloud-build-wic-b6`, from `cb0340c765781b159cb203a2b050484eb4f98d5f`. All runs
below are on the cloud container (Linux, 4 cores, `-n 2`), as user `checker`.

## S1: the yes (17036c262)

**Built.** `ci_yes.py`: `parse(text)` reads an entry `KEY=OWNER/NAME:VISIBILITY@LOGIN` into an
`Entry` (key as written, matched to a project in any case by `is_for`; `slug`, `url`,
`text()`); a key alone and every malformed entry raise `BadEntry`, whose words name the
look (`moxi rounds ci KEY`, which prints the entry whole). `read(entry, root=...)` reads
again, each time: origin's fetch address and every push address as git gives them
(`git remote get-url`, `--push --all`, so `insteadOf` and `pushInsteadOf` rewrites apply);
GitHub's full name and visibility for the repo and the push right (B5's
`ci_github.read_repo`); gh's login on github.com (`ci_github.read_account`). It answers
`Holds`, `Ended` (every difference in words, and the look named as the way to the new
entry) or `Unread` (each failed read; "Nothing was written, and it is tried again"). A
difference beside a failed read is `Ended`. It writes nothing.

**Tests.** `tests/test_ci_yes.py`, 42 tests: the entry's parts and any-case key; a key
alone refused with the look named; 12 malformed entries; an unknown visibility; holds,
with the two gh reads named; four ways of writing the address; a second push address of
the same repo; writes nothing; ended by origin at another repo, a second push address
elsewhere, an `insteadOf` rewrite, a `pushInsteadOf` rewrite, no origin, a renamed repo,
each changed visibility, no push right, another account (the whole words), a 404; every
difference named; a change found at the next read and gone again; failed reads kept apart:
no network, 401/403/500/502, gh missing, and a difference beside a failed read.

**For the next slice.** `ci_owned` calls `read` before each write.

## S2: the owned branch (1d9fd2420)

**Built.** `ci_owned.py`, `push(where, stage, entry, settings=..., by=...)`, in the order of
section 5:

1. The yes is read again; ended or unread stops it with its own words and `stop`.
2. git is asked `git -c remote.origin.pushurl= -c remote.origin.pushurl=URL remote get-url
   --push --all origin`. Anything but `[URL]` stops it: more than one address means this git
   doesn't empty the list (the words name git 2.46.0); one other address names each
   `url.*.insteadOf`/`pushInsteadOf` setting with "take it out, or make it leave that address
   alone".
3. `git ls-remote URL` (signed in as gh: `-c credential.https://github.com.helper=` then
   `!gh auth git-credential`). The target's head there must be a commit here and in the tip,
   else "main on GitHub is ahead. Pull it, merge it into the build and check again." No ref
   here moves: nothing is fetched.
4. The commits the push adds (`rev-list tip` less every commit GitHub has that is here) are
   each one of the three kinds: the build's own (in the tip, not in the target here, not in
   another open build's branch); reachable from a commit a landed build of this project
   recorded as `pushed` under the same entry text; or a landing merge the finish recorded
   for such a build whose tip was pushed and whose tree is that tip's tree. Others stop it,
   counted: "main has N commits that GitHub doesn't have and that no build sent there. Push
   main first.", or, for ones off the target, "BRANCH holds N commits ... such as another
   open build's". Every round of every project is read; a log that can't be read stops it.
5. The name `moxi/<branch>-<6 of a-z0-9>` (kept once on record under that entry) and the tip
   are recorded (`named`, with `was`) before the push. A new name is one the listing doesn't
   have (5 tries). A branch there at a commit the record doesn't name is left alone and
   named; one at the tip and named is taken as pushed (the crash after the push).
6. The yes is read once more, then `git -c pushurl= -c pushurl=URL -c credential... -c
   push.followTags=false -c push.recurseSubmodules=no -c submodule.recurse=false push
   --porcelain --no-follow-tags --recurse-submodules=no --force-with-lease=refs/heads/NAME:WAS
   origin TIP:refs/heads/NAME` (WAS empty for a new branch, so it is made only where nothing
   has the name). Made: `pushed`. Refused: `not pushed` with the hook's first `repo:` line
   quoted (`checking.refusal_line`).

Records: one event type, `owned.branch` (`stage`, `act`, `name`, `commit`, `entry`, `was`,
`said`), in `events.py` in one place, and one line in `board.py`'s `EVENT_STEPS` (the check
step): `test_board` pins that table to `events.TYPES`. Its words fall back to "owned
branch".

**The `ci` table is not touched.** No line of `ci_refs`, `checking` or `ci` changed in this
slice; `test_ci_refs` holds that a log with an `owned.branch` record gives the same
`recorded`, `of_build` and keep rule as before.

**An older rounds** reads a round with these events as it reads any type it doesn't know:
`log.read` checks no type (`events` docstring), and `state.fold` keeps an event with no
handler (`_HANDLERS.get(type, _kept)`), so the fold, the board and the index go on.

**The oldest git.** Git's own history: "remote: allow resetting url list" (
2024-06-14, commit 9badf97c4247), merged with the topic `jk/remote-wo-url` on 2024-07-02,
which is the 2.46.0 release notes' "Memory ownership rules for the in-core representation
of remote.*.url configuration values have been straightened out". So **git 2.46.0** is the
first whose empty `remote.origin.pushurl=` empties the list. Tried: git 2.43.0 (this
container's) keeps the person's push address and adds an empty one and the new one
(`p1`, ``, `one`); git 2.47.1 (built here from source) gives the one address alone. An
older git gets: "This git doesn't empty origin's push addresses for one command, so the
push would reach A, (empty), URL and not URL alone. Git 2.46.0 or later does: update git,
then check again. Nothing was pushed."

**Tests.** `tests/test_ci_owned.py` (S2 part, 23 tests; those that push are skipped on a
git older than 2.46.0): a new branch named before it is made; a new tip moved from the
commit on record (`was`); at the tip already; no tags and no submodules with
`push.followTags`, `push.recurseSubmodules`, `submodule.recurse` set; a push address of the
person's own not pushed to and the git config unchanged; two builds landed one after the
other with main not pushed, the third taken; a commit on main by hand (the design's words,
counted); a landing whose push was begun and never made; a landing from before the entry;
one under another entry; a recorded merge whose files differ; another open build's commit;
the target ahead on GitHub; a changed yes and an unread yes, each with nothing recorded; an
`insteadOf` rewrite; a git that doesn't empty the list (emulated on any git by leaving out
the empty setting); a name taken; a branch moved by somebody else; a hook that refuses,
quoted; a crash before the push, after it, and a branch at a commit the record doesn't name.
`test_events.py`: the type in the list and its fields. `test_ci_refs.py`: the one above.

**For the next slice.** The removal reads `owned()`; `_record(current_only=False)` lets a
removal write to a build that is no longer the stage's last.

## S3: the removal, the sweep, the skip (966edf621, 1f9d05766, 1d6642849)

**Built.** `ci_owned.remove(where, stage, by=...)`: from the records alone, the branch they
name, at a commit they name, with the yes it was made under read again and the address
asked as for the push, deleted by `git push --force-with-lease=refs/heads/NAME:AT origin
:refs/heads/NAME` through the hooks. Moved (a commit not on record) or under a yes that has
ended: `left alone`, named, never deleted. Gone: `absent`. A delete that fails, an unread
yes or an unread repo: `left`, owed, with "moxi rounds drop --leftovers --refs --remove
tries it again". Each is recorded. `owed(settings)` lists every ended build whose branch's
last record is `named`, `pushed`, `not pushed` or `left`; `remove_owed(one)` tries one again
and records nothing. `ci_refs.account` adds each owed one: "would go" while either
`sweep.armed` or `sweep.refs_armed` is off (both ship off, unchanged), else the fate of the
retry (removed, absent, kept for left alone, left). The `ci` table's part of the account is
unchanged.

`skip-ci-wait:B<n>`: `corrections.SKIP_CI_WAIT` and its `Kind` (taken back with `revoke:`,
ruled again with `--supersedes`); `skips.ci_wait_item`, `parse_ci_wait`, `ci_wait_gates`,
`ci_wait_skipped`; `ruling._skip_ci_wait` among the item forms. The gates of the pre-check's
skip and this one share `_one_stage_gates` (the pre-check's words are the same as before).
It needs the person's pointer as every ruling does.

README: one row in the rule table, saying no gate reads it yet. CHANGELOG: two entries.

After the whole suite: `state.py` keeps `owned.branch` as a record (`_kept`), and
`test_page_answers.py` has an example of the new ruling kind (1f9d05766); the removal's
commit is no longer named `at`, which the shown-time check read as a time, and
`ruling.py`'s paragraph is wrapped again (1d6642849).

**Tests.** `test_ci_owned.py` (S3 part, 8 tests): only the recorded branch at its recorded
commit removed while `moxi/one-zzzzzz` beside it stays; a moved one left alone; a gone one
absent; a yes ended since; an unread yes owed; a hook that refuses the delete, then the
sweep with both keys off, one on, both on and the hook still there (left), the hook gone
(removed), and again (absent); the sweep never touches an open build's branch or a prefix;
a removal recorded done is owed no more. `test_skips.py`, 9 tests: stands and taken back;
a second must replace the first; a stage of the round, `skip-ci-wait:` and `skip-ci-wait:check`
refused; the pointer needed; a skip of the check step doesn't cover it; it covers no step,
no action, no pre-check; a skip of the pre-check doesn't cover it. `test_corrections.py`:
its kind in the table, and taken back with nothing more.

## Tests and the check

All on the cloud container, Linux, 4 cores, `-n 2`; git 2.43.0 (the container's) unless
git 2.47.1 (built here from source, first on PATH) is named.

- **Baseline** at cb0340c, rounds' whole suite without browser tests: cut by its 1,500 s
  bound at 69%, with no failure up to there (this container is slower than the bound).
- **Whole suite at 966edf621**, in four parts by file: 3882 passed, 29 skipped (542 s);
  3623 passed (390 s); 3334 passed, 2 failed, 4 skipped (612 s); 3320 passed, 69 failed,
  2 skipped (287 s). The failures: `test_page_answers.py` (2) and `test_state.py` (1), each a
  table that lists every ruling kind or event type, mended in 1f9d05766; and
  `test_rule.py` (68), **red at the base too**: at cb0340c the same file gives 68 failed,
  102 passed ("moxi rounds: error: unrecognized arguments: Q1"), and at the tip 68 failed
  again. Not this build's.
- **After the mends**, the nine files this build touched or that list its types
  (`test_ci_yes`, `test_ci_owned`, `test_ci_refs`, `test_events`, `test_skips`,
  `test_corrections`, `test_state`, `test_board`, `test_page_answers`): git 2.43.0, 974
  passed, 28 skipped (the pushes, which need git 2.46.0); git 2.47.1, 1002 passed.
- **Browser** (`-m browser`, Chromium 1243 under Playwright's 1248 name): `test_browser_page`,
  `_round`, `_rounds`, `_acts`: 247 passed (658 s); `test_browser_answers`, `_home_questions`,
  `_home_feed`, `_home_pins`: 35 passed (87 s). No page changed, so no render test is added.
- **Five repeats** of `test_ci_yes.py` and `test_ci_owned.py` (they start git and the gh
  stand-in; none waits on time) with git 2.47.1: 73 passed each time.
- **Checks:** `moxi-dev check --only names`, `refs`, `pronouns`, `machine` on rounds: pass.
  `moxi-dev check --static` (local `main` set at the base for it): `times` failed on the
  name `at` in `ci_owned.py`, mended in 1d6642849, then every step passes.
  `moxi-dev check --only lint packages/rounds`: 3 contracts kept, no dependency issue.
  ruff on every touched file: pass.
- **The check by the queue** (`moxi rounds check`) is not run here: the lead sends it.

Deploy step for the lead: none. No setting, switch or migration.

## Decisions the design left open

Each with its weight and whether it forecloses anything.

1. **One event type, `owned.branch`, with an `act` field**, not a type per act. It keeps the
   change to `events.py` in one place, and the tables that pin every type
   (`board.EVENT_STEPS`, `state._HANDLERS`) one line each. Weight: low; B1 or B2 can add
   acts (a pull request's) without a new type. Forecloses nothing.
2. **Files beyond the 15**, each with why: `board.py` (one line: `test_board` holds
   `EVENT_STEPS` equal to `events.TYPES`), `state.py` (one line: `test_state` holds
   `_HANDLERS` equal to `events.TYPES`; the record changes no state, `_kept`), and
   `tests/test_page_answers.py` (one line: its table holds an example of every ruling kind
   in `corrections.KINDS`). The design's 15 didn't count these three tables.
3. **What is a difference and what a failed read.** A 404 on the repo is a difference (an
   answer: no such repo for the account); every other refusal, no network, gh missing, not
   signed in and a locked keyring are failed reads. No `origin` at all is a difference. A
   difference beside a failed read ends the yes. Weight: medium; B1's words and the look
   build on it. Forecloses nothing.
4. **Letter case.** Addresses compare in any case (GitHub does); GitHub's full name and the
   login must be the entry's letter for letter, so the entry the look prints (GitHub's own
   spelling) holds and a rename that only changes case ends the yes. Weight: low.
5. **The three kinds, in git.** "The build's own": in the tip and neither in the target
   here nor in the head of another open build's branch of the project. "Sent": reachable
   from a commit a landed build recorded as `pushed` under the same entry text. "The merge":
   a recorded landing (not a fast-forward) of such a build whose tip was pushed and whose
   tree is that tip's tree. A commit GitHub has (any ref `ls-remote` lists that is a commit
   here) is never counted. Weight: medium; it decides what may go out. Forecloses nothing.
6. **The target's head is read, not fetched:** `git ls-remote URL`; a head that isn't a
   commit here, or isn't in the tip, is "ahead". So not even `FETCH_HEAD` moves. Where
   GitHub has no target branch at all, nothing is ahead, and every commit not on GitHub
   must still be one of the three kinds (so a fresh repo gets "Push main first").
7. **The pinned address is `ci_owned.address(entry)`**, `https://github.com/OWNER/NAME.git`;
   the tests put a bare folder in its place. No setting or flag was added for it.
8. **The sign-in:** `-c credential.https://github.com.helper=` then
   `-c credential.https://github.com.helper=!gh auth git-credential`, for the push, the
   read and the delete alone. The person's config is never written.
9. **Names:** six characters of `a-z0-9` from `secrets`; a name the repo lists is passed
   over, five tries, then the push stops. The name is kept for the build while its entry
   is the same; under a new entry the build gets a new name.
10. **The yes is read twice around the write:** at the start, and again after the `named`
    record, right before `git push`; ended or unread there records `not pushed` with why.
11. **A push that ran past its time limit** is recorded `not pushed` with git's words. If
    it was made after all, the next push finds the branch at the tip, which the record
    names, and records it `pushed` without pushing again.
12. **The removal accepts any commit the record names for that name**, not only the last,
    the same rule as after a crash. One at any other commit is left alone.
13. **The sweep records nothing.** `drop --leftovers --refs` says it changes no round's
    records and takes no `--as`, so `remove_owed` writes no record: a branch the sweep
    removed is listed `absent` at each later sweep, and a dry run lists each owed one as
    "would go" without reading the remote. Weight: low; a later stage may let the sweep
    record an end. Forecloses nothing.
14. **Nothing calls `push` or `remove` yet.** The build's end in `finishing.py` and
    `dropping.py`, and the check, are B1's files; B1 calls `ci_owned.push` from the check
    and `ci_owned.remove` at finish and drop, and `ci_yes.read` again at the landing. The
    done-when line holds for the functions, proved against a bare repo.
15. **The skip's gates** share one helper with the pre-check's (`_one_stage_gates`); the
    pre-check's words are unchanged.
16. **The README** has one row for the skip (it can be recorded today, through `rule`),
    saying no gate reads it yet; the push and the removal are in the changelog only, as
    nothing a person runs reaches them.

No question for the operator.

## The cloud session

- **The notes copy** was at `/home/user/moxi-notes`, beside the checkout: 845M, 40197 files.
  How long its clone took can't be told from here. Read: `cloud-prompt-b6.md`,
  `brief-b6-build-1.md`, `note-b6.md`, `slices-b6.txt`, `base-b6-1.md`, `design.md`
  (sections 2, 3, 5, 10, 12 and the data block), `lead-notes.md`, `b5-build.md` (S2, S3,
  "What B1 has to call"). No file the brief or design sent me to was missing. No picture
  was needed.
- **Not done here that a builder on the lead's computer does:** the rounds commands
  (claim, next, check, merge-target, finish, switch; no switch was added); the Windows
  and macOS runs (mini-2, mac-1); Firefox and WebKit runs and a render set; the commit
  step (`moxi repo rules` and its Commit-Check line: commits here end with `[skip ci]` and
  no trailer); the skills (module-shaping, commit): CONTRIBUTING.md was read instead, and
  the public surface added is module API only (`ci_yes`, `ci_owned`, one event type, one
  ruling item), no command, setting or flag.
- **Installed or worked around:** uv's native TLS, the user `checker`, tini (about 2 min);
  git 2.47.1 built from source into `/opt/git-new`, since the container's 2.43.0 doesn't
  empty the push list and the push tests need 2.46.0 (about 6 min, in the background);
  Chromium 1243 linked under the 1248 name Playwright asks for (under a minute). The
  baseline run ran past its bound (25 min). Identical polling commands returned a cached
  answer, so polls were varied.
- **Times (UTC):** first command 2027-01-01 04:50:41; last push 2027-01-01 06:23 UTC (the push of this report). Test and check
  runs took about 95 minutes of the wall time (the baseline 25, the whole suite 31, the
  browser suites 13, the static checks 7, the rest short runs).
- **Tokens,** summed once per message id from this session's transcript
  (`/root/.claude/projects/-home-user/<session>.jsonl`), at 2027-01-01 06:23 UTC: input_tokens 327, cache_read_input_tokens 36,244,654, cache_creation_input_tokens 267,801, output_tokens 117,833, requests 174.

## Hand-in

state: done
left: none
owed: on Windows (mini-2), with git 2.46.0 or later: uv run --locked python -m pytest packages/rounds/tests/test_ci_yes.py packages/rounds/tests/test_ci_owned.py packages/rounds/tests/test_ci_refs.py packages/rounds/tests/test_events.py packages/rounds/tests/test_skips.py packages/rounds/tests/test_corrections.py packages/rounds/tests/test_state.py packages/rounds/tests/test_board.py packages/rounds/tests/test_page_answers.py -n 2
owed: on macOS (mac-1), with git 2.46.0 or later: the same command
owed: rounds' browser suite in Firefox: uv run --locked python -m pytest packages/rounds -m browser --ui-browser firefox -n 2
owed: rounds' browser suite in WebKit: uv run --locked python -m pytest packages/rounds -m browser --ui-browser webkit -n 2
owed: the check by the queue at the tip: moxi rounds check moxi/way-in-for-ci B6 --wait

All three slices are built and committed on `claude/cloud-build-wic-b6`: S1 in 17036c262,
S2 in 1d9fd2420, S3 in 966edf621 with its mends in 1f9d05766 and 1d6642849; this report
is the last commit. Nothing is in the tree uncommitted. `test_rule.py`'s 68 failures are
red at the base too. On a git older than 2.46.0 the push tests skip, so a test machine
needs a newer git for them to count. The builder finishes by the commission block; the
lead queues the finish.
