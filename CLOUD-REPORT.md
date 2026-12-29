# B1 build report: the cloud pull finds a session under any configured account

Stage B1, one slice, built in a cloud session on branch `claude/cloud-build-cpa-b1`
from base `d19ec98dafc193edccc01f9bc73f50f4f78b837a`. This file stands for the
`b1-build.md` the brief asks for in the round folder.

## Slice 1: the one fix

**Commit:** `e6f90107` "sessions: find a cloud session under any configured Claude Code
account". One package touched: `packages/sessions`.

**What it built**

- `cloudpull.account_envs()`: a pull's environment under each row the core's `accounts`
  setting has for Claude Code, with the account's id, the default account's first, then
  the others in the setting's order. The environments differ in the account's folder
  (`CLAUDE_CONFIG_DIR`) alone. With no row, or a setting that can't be read, it is the one
  environment with no id. `pull_env()` is the first of them, so every caller of it
  (doctor, the folder look) gets what it got before.
- `cloudpull.pull_locked` takes `envs` and `account`. It asks each account in turn; each
  try is one run of the existing per-account code (the teleport, and the second run with
  the repository Claude Code asks for). It goes on to the next account only when the
  answer is `not-found` and the try left no stop. Any other answer ends the round. So the
  pull's answer is `not-found` only when every account said so.
- The account whose try copied the session (`ok`) is put on the `Pulled` (`account`) and
  written into the session's list entry under the key `account` (`cloud.ACCOUNT`) by
  `record_outcome`. A later pull asks that account alone while the setting still has its
  row; when the row is gone, every account is asked again and the new one is kept.
- The three-tries rule: `record_outcome` runs once per pull, so a round of all accounts
  is one miss. Nothing in `cloud.after_pull` changed.
- `cloudpull.pull` takes `envs` (None: `account_envs()`); the timer's run reads the
  environments once and passes them to each pull.
- With one row or none there is one environment, the loop runs once, and no entry gets
  an `account` key.
- Unchanged: `_teleport`, `_settle_stop`, `_judge`, all of `cloudstop.py`, the command
  line (`command()`), and `cloud.after_pull`.
- Docs: the module docstrings of `cloudpull.py` ("The accounts") and `cloud.py` ("The
  account"), the README's paragraph on the pull's account, and a CHANGELOG entry.

**Tests added** (`packages/sessions/tests/test_cloud_accounts.py`, 17 tests, all with the
stand-in child of `cloud_kit`; account names `usual` and `spare` are made up):

- a session only the second account holds is copied, its account kept, the command line
  the same under both accounts;
- a later pull asks only the account that held it;
- a session the default account holds asks no other;
- an account whose row is gone is forgotten and every account asked;
- the timer's run finds each session under its account;
- a session no account holds is set aside after three rounds (six answers), with one
  miss counted per round;
- any answer but `not-found` (refused, no history, no sign-in) ends the round at its
  account;
- a spending answer trips the stop under the second account as under the first (one
  test, run for each account, comparing the whole stop file's content, then showing
  nothing starts);
- a spending answer that also says "Session not found" under the first account asks no
  second;
- the stop file is there through each account's try, written before each child starts,
  and gone only after the proof;
- while pulls are stopped no account is asked;
- with one row, or no row, nothing changes: same calls, same entry keys, three answers
  set a session aside.

Test kit: the fake `claude` takes changes per account folder (`homes` in its scenario),
and `assert_nothing_starts` moved from `test_cloud_proof.py` to `cloud_kit.py` unchanged,
so both files use it. No test of `test_cloud_proof.py` changed.

**Test results** (Linux, Python 3.12, this sandbox, at most `-n 2`, one run at a time)

| Run | Result |
| --- | --- |
| `test_cloud_pull.py` whole | 60 passed |
| `test_cloud_proof.py` whole | 40 passed |
| `test_cloud_stop.py` whole | 26 passed |
| `test_cloud_accounts.py` whole | 17 passed |
| `packages/sessions` whole (plain pytest) | 3253 passed, 13 skipped, 70 s |
| `packages/sessions -m browser`, Chromium | 457 passed, 24 skipped, 820 s |

The suite and the browser run were started detached, with no `claude` process above
them. I did not collect the reasons of the 13 and 24 skips.

**Repeats.** `test_cloud_accounts.py` with `test_cloud_proof.py`, `-n 2`, 57 tests: the
five repeats the repo's lines ask for gave four passes and **one run with 1 failed, 56
passed** (the third; it took 10.2 s where the others took about 6.5 s). I had kept only
the last line of that run, so I do not know which test failed or in which of the two
files. I then ran the same command 58 more times with the output kept, 20 of them with
three CPU-bound processes beside it: all 58 passed. So: 1 failure in 63 runs, not
reproduced, not explained, and not shown to be absent at the base (I did not repeat the
base). The checker should treat it as open.

**Checks**

- `moxi-dev check --only names` on `packages/sessions`: one finding in my new test's name
  (MX3, "folder"), fixed; clean after.
- `ruff check` on the five Python files touched: passed.
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine,
  times, reads, starts all pass).
- `moxi-dev check --only lint packages/sessions`: exit 0.
- No red test, so nothing to compare with the base.

**What the next slice must know:** there is no next slice.

## Decisions the design left open

1. **Which of the two ways.** Built: try each configured account in turn and keep the
   one that held the session. The other way (record the account when the session is
   recorded) has nothing to read it from: an id reaches Moxi from `startup`, the cloud
   module or a hand, and none of them names an account. Weight: small. Forecloses
   nothing: the `account` key is the same one the other way would write.
2. **What counts as "found".** Only an `ok` pull keeps the account. `no-history` and
   `no-checkout` also mean the account knows the session, but they are kept out so the
   key is written on sure evidence alone; such a session costs one extra free answer per
   round. Weight: small. Forecloses nothing.
3. **Only `not-found` moves on.** A `refused` or `failed` answer under the default
   account (for instance, that account is not signed in) ends the round there, so a
   session under the second account is not reached until the default account answers
   "not found". The fix's text names "not found" alone, and this keeps the number of
   children per round smallest. Weight: medium, because a default account that is signed
   out hides the others. Forecloses nothing.
4. **A kept account that later says "not found"** is asked alone, as the fix's text has
   it; three such rounds set the session aside. Weight: small.
5. **The `account` key is written only where the setting has several rows.** With one
   row or none the entry is as before. `Pulled.as_dict()` (the `--json` of a pull) is
   unchanged. Weight: small.
6. **Left out, not asked for:** `moxi doctor sessions` still checks the sign-in of the
   default account only (`doctor.py` uses `pull_env`). A second account that is signed
   out shows only as a failed pull. Weight: small; a follow-up, not part of this fix.
7. **Public surface added** (decided from CONTRIBUTING.md, without the module-shaping
   skill): `cloudpull.account_envs`, the `envs` and `account` parameters of
   `pull_locked`, `envs` of `pull`, `Pulled.account`, `cloud.ACCOUNT`. None is in
   `moxi_sessions.api`.

No switch was added: no setting, and no step after landing. No deploy step. For the
lead: `cloud.enabled` was never turned on and no live pull was run; the first live pull
on a machine with two accounts is still a person's to make.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout: 723M (`du
-sh`), 34,637 files outside `.git` (34,670 with it). It was cloned before my first
command, so I can't tell how long the clone took. Nothing in it was changed.

Files read: `cloud-prompt-b1.md`, `brief-b1-build-1.md`, `the-fix.md`, `round-note.md`,
`base-b1-1.md`, `lead-notes.md`, `slices-b1.txt` (all in
`notes/designs/listed-fixes-cloud-pull-tries-every-account/`), and
`notes/reports/2026-12-29-four-switches-read.md` (section 2). Not read:
`queue-cpa-b1-vb1.md`, the checker's brief.

Sent to and not there:

- the frozen design with a builds section (named in the brief's repo lines): the round
  folder has none; `the-fix.md` is the whole scope, so I could go on;
- earlier stages' build reports and `b1-build.md` (the brief): none exist, this is the
  first build; could go on;
- the commit skill and the module-shaping skill (the brief's repo lines): not here; I
  used CONTRIBUTING.md and `git log`.

**What this session could not do that a builder on the lead's computer does**

- the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
- the test machines (mini-2, mac-1) and `moxi remote run`: no Windows or macOS run;
- the commit step: no `moxi repo rules`, so no Commit-Check line;
- skills: none of the named ones;
- Firefox, WebKit, a render set, a look at a render picture.

**Installed or worked around**

- `native-tls = true` in `/etc/uv/uv.toml`, user `checker`, `uv` and the CA bundle
  copied, `tini` installed: under 1 minute together;
- the first `uv run` built the workspace's packages: about 10 seconds;
- Chromium: Playwright asks for revision 1248 and the sandbox has 1243; symlinked
  `chromium-1248`, `chromium_headless_shell-1248` and `ffmpeg-1013` to the 1243 and 1011
  folders under `/home/checker/.cache/ms-playwright`: about 1 minute. The browser tests
  ran on the older build;
- `moxi-dev check --static` refuses `--base`; ran it without: 2 seconds lost.

**Times (UTC).** First command 07:56:32. The fix's commit pushed 08:32:46; the report's
push follows this file. Of the 36 minutes to the first push, about 30 were test and check
runs (the browser run 13.7 minutes, the repeats about 9, the static and single-step
checks about 6, the suite and the named files about 2).

**Token count** (this session's transcript,
`/root/.claude/projects/-home-user/f06085df-5683-57d4-88f9-fdbd098859a6.jsonl`, summed
once per message id, taken 08:32:54 UTC, before this report was written): input_tokens
70; cache_read_input_tokens 5,265,701; cache_creation_input_tokens 160,060;
output_tokens 32,915; requests 37.

## Hand-in

state: done
left: none
owed: Windows and macOS runs of the changed and new test files, from the repository's root on each: `uv run --locked python -m pytest packages/sessions/tests/test_cloud_accounts.py packages/sessions/tests/test_cloud_proof.py packages/sessions/tests/test_cloud_pull.py packages/sessions/tests/test_cloud_stop.py packages/sessions/tests/test_cloud_checkout.py packages/sessions/tests/test_cloud_merge.py packages/sessions/tests/test_cloud_took.py -n 2` (the last three use the changed `cloud_kit.py`), under `timeout -s INT -k 30 600` where there is one
owed: Firefox and WebKit runs of the sessions browser tests: `uv run --locked python -m pytest packages/sessions -m browser -n 2 --ui-browser firefox` and the same with `--ui-browser webkit` (I read the option's name in `moxi_ui.testing` and did not run it)
owed: the one failed repeat (1 of 63 runs of `test_cloud_accounts.py` with `test_cloud_proof.py`, test unknown) looked at: `uv run --locked python -m pytest packages/sessions/tests/test_cloud_accounts.py packages/sessions/tests/test_cloud_proof.py -n 2`, repeated, and the same at the base for `test_cloud_proof.py` alone
owed: no render set and no look at a render picture were made; no page file changed, so I believe none is due
owed: the check (`moxi rounds check`) and the finish are the lead's or the queue's; the commit carries no Commit-Check line
way: each configured account is tried in turn, the default first, and the account that held the session is kept in its list entry; recording the account when the session is recorded was not possible with the smaller change, because nothing that hands Moxi a session id names an account.
stop: unchanged; `_teleport`, `_settle_stop` and `cloudstop.py` are untouched, and `test_a_spending_answer_trips_the_stop_under_the_second_account_as_under_the_first` in `packages/sessions/tests/test_cloud_accounts.py` (run once per account) shows the same stop file content and that nothing starts after it; `test_the_stop_file_is_there_through_each_accounts_try_and_gone_between_only_on_proof` shows the file is written before each child starts.
proof: `test_cloud_pull.py` 60 passed, `test_cloud_proof.py` 40 passed, `test_cloud_stop.py` 26 passed, each whole, none failed or skipped (Linux, this sandbox).

The slice is built in `e6f90107` and pushed. One thing is not clean: a single failed
repeat I could not reproduce or name, described under "Repeats" above. No live pull was
run and `cloud.enabled` was never turned on.
