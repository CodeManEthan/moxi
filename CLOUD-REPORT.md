# b2-build: moxi/starter-cloud-first B2, the check's sender takes its kind

Built in a Claude cloud session, on branch `claude/cloud-build-scf-b2` from
3508609f1cdcc2f6ed72bd63aaa356d7d7650852 (the build's base; the commission names the branch
`cloud-sender-takes-kind`). This file is the round's `b2-build.md`, written here as the cloud prompt asks.

## S1: the check's sender takes its kind as arguments

**Commit:** 9f9ed8edb `rounds: the cloud check's sender takes what it sends as a kind`.

**What it built**

- `cloud_place.py` gains the part every cloud sender shares, ahead of `CloudPlace`:
  - `SendKind`, a frozen dataclass naming what a sender sends: `word` (the words of advice, and the
    quiet gate's ticket word; `words` is its plural), `requested`, `sending`, `sent` (its record types),
    `table` and `settings_of` (its settings table's name, and the reader of that table with its
    defaults), `sessions_dir` (its count file's folder), `command` (its command, for the words of
    advice), `result_of` (what ended a request) and `read` (the read of a request's branch).
  - `CHECK`, the check's kind: `check`, `check.requested`, `check.sending`, `check.sent`, `cloud_check`,
    `cloud-sessions`, `moxi rounds check {name} {stage}`, `settings.cloud_check`,
    `cloud_check.result_of`, `cloud_check.read_result`.
  - Moved from `cloud_send` and given the kind as a required keyword: `sends`, `sent_unended`,
    `refused_since`, `standing`, `request_numbered` (was `_request_numbered`), and
    `idle_under_lock`, the body of `Checked._idle_under_lock`, which finds the booked request only
    among the records of its own kind (`kind.requested`) and judges it by that kind's `result_of`,
    `read` and `standing`.
  - Moved unchanged: `Standing`, `TakesNothing`, `Answer`, `judge`, `one_line` (was `_line`), the
    outcomes `STARTED`/`UNCLEAR`/`REFUSED`, the states `NONE`/`DONE`/`ANSWERED`/`RUNNING`/`UNSENT`/`DEAD`,
    `LATER`, `SAID_CHARS`.
  - `cloud_place` no longer imports `cloud_send` at import time (a `TYPE_CHECKING` import for its
    annotations, and a local import in the seven functions that use it), so `cloud_send` can import
    from it whichever of the two is imported first.
- `cloud_send.py` keeps every name it had (its `__all__` is unchanged, and so are `_line`,
  `_request_numbered`, `SESSIONS_DIR`, `SAID_CHARS`, `LATER`): the moved names are imported from
  `cloud_place`, and `sends`, `sent_unended`, `refused_since`, `standing` and `_request_numbered` are
  wrappers that pass `CHECK`. `SENDING`, `SENT` and `SESSIONS_DIR` are read from `CHECK`.
  `sessions_file`, `Sessions`, `push` and `at_work` take a keyword `kind`, the check's by default:
  the count file's folder, the "run the check again" advice, the `cloud_check.push_env` words, and the
  quiet ticket's word come from it. `Checked` has a class attribute `kind = CHECK` and reads its record
  types, settings table, result, standing, refusals, count file, push words, ticket word, command and
  words of advice (`the check is pushed...`, `the check was not sent...`, `the check could not be sent
  ...`, `cloud_check.start ...`, `the line of <repo>'s checks ...`, `... 1 check ahead`) from it.
  `Checked._idle_under_lock` calls `cloud_place.idle_under_lock` with `self.kind`.
- `tests/test_cloud_send_kinds.py` (new, 9 tests) runs the shared functions with a second kind,
  `trial`, which exists only in that file (record types written straight to the log, since no log
  type knows them): the check's kind keeps its names on disk and in its records; `sends`,
  `refused_since`, `sent_unended` and `standing` read only their own kind's records, also on a branch
  that the check's request has too; `request_numbered` finds a request only as one of its kind; a
  booking is judged only by its own kind's rule (a trial booking that names the line of an unsent
  `check.requested` stays, though the check's rule would give it away, and the reverse); a booking
  with no worktree or no round stays; a trial's count is a file of its own beside the check's, with a
  note of its own; `at_work` takes a ticket of the kind's word; a `Checked` of the trial kind reads its
  own table and says "2 trials ahead" / "1 trial ahead".
- `CHANGELOG.md`: one entry under Unreleased.

No setting, event type, command or file for a cloud build is added. The count file, the turn and
request locks and the "takes nothing now" note stay where they are on disk.

**Tests and checks (this sandbox, Linux, 4 cores, Python 3.12, -n 2)**

- Baseline, the whole rounds suite at the base (run while the edits were being made, so one red in it
  is not proof of the base): 69 failed, 12,799 passed, 6 skipped in 25 min 34 s. 68 of the reds are
  `tests/test_rule.py` (argparse: "unrecognized arguments: withdraw:Q1" and the like); run again at the
  base alone (changes stashed): 68 failed, 102 passed, so they are red at the base too and nothing of
  this build touches them. The other, `test_check_cloud_flags.py::test_no_wait_is_refused_where_nothing_starts_the_check_now[no machine and no cloud]`,
  passed at the base alone (2 passed) and in both runs on the change.
- First run of the 21 test files that read cloud_send, cloud_place or cloud_check, on the change:
  10 failed. Nine were the booking tests of `test_check_in_cloud_send.py`, which fake
  `cloud_send._monotonic`: the moved `idle_under_lock` took the time left for its read on
  `cloud_place`'s clock. Mended (the caller gives the time left, `within_s`), with no test file
  changed; the tenth was a typo in the new file.
- After the mend, the same 21 files: 1,619 passed, 1 skipped (6 min 31 s).
- The whole rounds suite at the tip 9f9ed8edb: 68 failed, 12,809 passed, 6 skipped in 25 min 16 s. Every
  red is one of the 68 in `tests/test_rule.py` that are red at the base.
- rounds' browser tests at the tip (`-m browser`, Chromium only): 228 passed in 10 min 9 s.
- `tests/test_cloud_send_kinds.py` five times at -n 2: 9 passed each time (1.8 s, 54.2 s, 3.0 s, 1.8 s,
  1.8 s; the 54 s run was slow from its start, and no test in the file waits on a time).
- `moxi-dev check --only names` on rounds: exit 0; `--only refs`, `--only pronouns`, `--only machine`:
  exit 0; ruff on the three Python files: all checks passed.
- `moxi-dev check --static` at the tip: exit 0 (tags, refs, names, ruff, release, pronouns, machine, times,
  reads and starts pass). It counts changes since the local `main`, which in this clone is 1,613 commits
  behind the base, and refuses `--base` with `--static`; so local `main` was pointed at the base for that
  run and put back afterwards (never pushed).
- `moxi-dev check --only lint packages/rounds`: import contracts 3 kept, 0 broken; deptry no issues in
  src or tests; exit 0.

**What the next stage must know (B4, the build's sender)**

- Make the build's kind a `cloud_place.SendKind` and pass it everywhere: `cloud_place.sends`,
  `standing`, `refused_since`, `sent_unended`, `request_numbered` and `idle_under_lock` require it;
  `cloud_send.Sessions(repo, kind=...)`, `sessions_file`, `push` and `at_work` take it with the check's
  as their default, so leaving it out means the check's.
- `Clock`, `Sessions`, `push`, `remote_head`, `request_lock` and `turn_lock` stayed in `cloud_send`
  (see decision 1); import them from there.
- The locks take no kind. `request_lock(repo, name, stage)` is one file per stage: a build's request
  of stage B4 and that stage's check would share it unless the build's sender gives its own path, and
  whether a build shares the project's turn with the checks (`turn_lock`) is the build's sender's
  choice.
- `idle_under_lock` needs a `worktree` to read a branch from and a `within_s` on the caller's clock.

## Decisions the design left open

1. **Clock, Sessions, push and remote_head stay in cloud_send** (minor, forecloses nothing). The
   design lists them among the half that is general already and says what both senders use moves to
   cloud_place. The check's tests replace `cloud_send._now`, `cloud_send._monotonic`,
   `cloud_send._sleep`, `cloud_send.push` and `cloud_send.remote_head` by module attribute; moved,
   those classes and functions would read cloud_place's, and the tests would need changing, which this
   stage may not do. They are general already, take the kind where they name anything of it, and B4
   imports them from cloud_send. A later move needs those tests to patch the new place.
2. **The kind carries two readers beside the design's five names** (minor): `result_of` and `read`,
   since a request's state and a booking's give-away depend on what ended a request and what its
   branch holds, and a build's are not a check's. Without them `idle_under_lock` would still judge a
   build's booking by the check's result.
3. **In cloud_send the kind defaults to the check's; in cloud_place it is required** (minor). Every
   call and test of the check stays as it was; a shared step can't be called without saying its kind.
4. **The locks take no kind** (minor, forecloses nothing): the design's list does not name them, and the
   note says they stay where they are. See "what the next stage must know".
5. **cloud_check.py and checking.py are unchanged** (minor): the design's file list names them, but
   every name they use from cloud_send is kept, so nothing there needed to change.
6. **`Checked.kind` is a class attribute, not a constructor argument** (minor): the check's sender
   sends only checks; another sender of `Checked`'s shape names its kind in a subclass, as the new test
   does.
7. **`idle_under_lock` takes `within_s`, a callable, rather than `ends_s`** (minor): the time left for a
   read is on the caller's clock, which the check's tests fake.

No restriction and no lost capability came in. Nothing here is a switch, and there is no deploy step.

## The cloud session

- **The notes copy:** at /home/user/moxi-notes, beside the moxi checkout. It is 753M, with 36,285 files. It was
  cloned before my first command, so I can't say how long that took. I read `cloud-prompt-b2.md`,
  `brief-b2-build-1.md`, `note-b2.md`, `base-b2-1.md`, `slices-b2.txt`, `design.md` (sections 1, 2, 5, 6, 9,
  13 and the data block's B2 and E1 rows), and parts of `lead-notes.md`, `round-note.md` and `queue-scf-b2-vb1.md`
  (the B2 lines, and what the build's checker will look at). Every file the brief, the note or the design sent me
  to was there. Only the lead's computer paths were missing, and the prompt says they don't exist here. No
  earlier stage's build report was there to read, and none was owed: B2 waits for nothing.
- **What this session could not do that a builder on the lead's computer does:**
  - It ran none of the rounds commands (claim, next, check, merge-target, finish, switch): there is no round store
    here, and no switch was needed.
  - It had no test machines: no mini-2 run (Windows), no mac-1 run (macOS), no moxi remote run.
  - It had no `moxi repo rules` commit step, so there is no Commit-Check trailer. The commits use a plain message
    ending in `[skip ci]`, under this place's own identity.
  - It had no skills (commit, module-shaping). I used CONTRIBUTING.md instead: keyword-only bools, `kind` as the
    name of the description, a sorted `__all__` between keep-sorted marks, and backticked names that exist. The
    new public surface, `cloud_place.SendKind`, `CHECK` and the moved functions, is listed in
    `cloud_place.__all__`.
  - It had no Firefox or WebKit runs and no render set.
  - It used no `vm-static.sh`: `moxi-dev check --static` and `--only lint` ran here.
- **What I installed or worked around:**
  - uv's native-tls setting, the `checker` user, uv and the CA bundle copied over, and safe.directory: about 1 min.
  - tini from apt: under 1 min.
  - Chromium for Playwright: Playwright asks for revision 1248 and 1243 is preinstalled, so I symlinked it under
    that name. About 2 min, and the browser tests passed on it.
  - A foreground command here ends after 120 s, not 10 min. Every test run went to the background with a log,
    which cost nothing but polling. Several back-to-back `sleep` polls came back at once with stale times, so I
    switched to a bounded `until grep` loop.
  - `moxi-dev check --static` against the old local `main`: about 2 min, as above.
  - uv rebuilt the editable packages whenever the checkout's owner changed: a few seconds each time.
- **Times (UTC):** first command 2026-12-30 05:19:22; last push 2026-12-30 06:44 UTC (this report's push). Test and check runs took about 80 min of
  the 85 min wall time. They overlapped the writing: the baseline suite was 25.5 min, the cloud files 12 min, the
  whole suite at the tip 25.3 min, the browser tests 10.2 min, the repeats 1 min, and the static, lint, names,
  refs, pronouns and machine checks about 8 min.
- **Tokens** (this session's transcript, newest .jsonl under /root/.claude/projects, summed once per message id,
  taken 2026-12-30 06:43:11 UTC): input_tokens 233, cache_read_input_tokens 21,898,252,
  cache_creation_input_tokens 212,026, output_tokens 75,343, over 123 requests.

## Hand-in

state: done
left: none
owed: the Windows run of the changed and new test files on mini-2 (through the mini-2 turn script): `moxi remote run mini-2 -- uv run --locked --all-packages pytest packages/rounds/tests/test_cloud_send_kinds.py packages/rounds/tests/test_check_in_cloud_send.py packages/rounds/tests/test_check_places_cloud.py packages/rounds/tests/test_check_cloud_choice.py -n 2 -q -p no:cacheprovider`
owed: the macOS run of the same files on mac-1: `moxi remote run --system-temp --env UV_PYTHON=3.12 mac-1 -- uv run --locked --all-packages pytest packages/rounds/tests/test_cloud_send_kinds.py packages/rounds/tests/test_check_in_cloud_send.py packages/rounds/tests/test_check_places_cloud.py packages/rounds/tests/test_check_cloud_choice.py -n 4 -q -p no:cacheprovider`
owed: rounds' browser tests in Firefox and WebKit, which can't run here: `uv run --locked python -m pytest packages/rounds -m browser -n 2 --ui-browser firefox`, then the same with `--ui-browser webkit`. No page file changed, so no render set or render test is owed.
owed: the scoped check, sent by the lead or the queue: `moxi rounds check moxi/starter-cloud-first B2 --wait`

S1 is built in 9f9ed8edb and pushed on claude/cloud-build-scf-b2. Nothing of it is uncommitted. No existing test
file changed, and no setting, event or command for a cloud build was added. The 68 reds of `tests/test_rule.py`
are red at the base too: they belong to whoever owns `moxi rounds rule`, not to this build. The brief names the
finish as the builder's, but this build hands in all the same, and the lead queues the finish.
