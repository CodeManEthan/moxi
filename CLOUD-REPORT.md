## Fix pass (lia-b1-f1)

Written in a cloud session in place of the first builder's text. It goes after the sections already in b1-build.md.

Base: `6228e4bdb` on `claude/cloud-build-lia-b1`. That is the lead's `33b7b7b693`, the same files under another hash. Fix commit: `2ab225f66` on `claude/cloud-build-lia-b1-f1`. The report commit comes after it.

**Merge:** none. Main was not fetched or merged. The brief's lead note says this pass takes no merge.

### Findings

- **L1 (major), fixed.** After a refused bootstrap with the label still listed, `_load` now reads that label's own state with `launchctl print gui/<uid>/<label>` (new `_state`; parsed by `_label_state`).
  - The line it reads is the one with a single tab in front. The nested coalition lines say `state = active` even while the job is ending, so they are skipped.
  - A state that names a signal (`SIG…`) is a job on its way out. The load waits for the label to go (by `_load_again.gone`, at most `UNLOADED_WAIT_S`) and then bootstraps again. That second answer counts.
  - An unknown word, or no readable state (the print failed, or it has no own `state` line), is waited for the same way.
  - If the label is still listed at the bound, the start **fails**. It never reads ok.
  - The failure's words say which case it was:
    - ending: "<label> was still ending (state = SIGTERMed) 5 s after launchd refused its bootstrap"
    - unreadable: "… still lists 5 s later, with the state 'x' / no state, which Moxi can't read as loaded or ending"
    - Both end with "`launchctl print gui/<uid>/<label>` looks again, and once the label has gone, `launchctl bootstrap gui/<uid> <plist>` starts it".
  - If two own-state lines are present, one that names a signal wins. This is how I read the rule "a state that turns from loaded to ending while it is read counts as ending".
- **L2 (minor), fixed by the same change.** `LOADED_STATES` = `running`, `not running`, `waiting`, `spawn scheduled`. These are "already loaded" and answer at once, with no wait. So `start`, `enable` and `start_id` on a running daemon, and the settle step's resume (through `start_id`), answer after one bootstrap, one domain read and one label read.
- **The fence (`units/_fence.py`).** Its launchd `print` verb now takes `gui/<uid>` or `gui/<uid>/<label>`. This file is not on the scope's list, but the fence refused the label read without the change, so the fix needs it. The verb set is unchanged (still `print`), so the pinned set test holds.
- **Texts.**
  - `_launchd.py` module and `_load` docstrings, `_load_again.gone` docstring.
  - README: the macOS line under units.
  - CHANGELOG: the Unreleased entry, which described the old "waits, then already loaded" behaviour.

### Tests

The stand-in launchd (`FakeLaunchctl`) now answers `print gui/UID/LABEL`:
- `SIGTERMed` while the label is ending, `running` with a pid, otherwise `not running`
- `states` overrides the state, and None means no state line
- a label that is not listed is exit 113

Its text is `LABEL_PRINT`, the crashing probe's whole print with the machine's path, uid, asid and environment taken out. `fake_launchctl.py` (the shared fake of the load-again tests) answers a label print too.

New tests, in `test_units_launchd.py`:
- test_a_labels_state_is_its_own_line_never_a_nested_one[running, SIGTERMed, spawn scheduled, not running]: the fixture, with its nested `state = active` lines.
- test_a_print_with_no_state_of_its_own_reads_none_and_a_signal_wins
- test_a_start_of_a_loaded_job_is_already_loaded_at_once[running, not running, waiting, spawn scheduled]: counts the calls exactly, and `gone` is patched to raise. No clock.
- test_an_enable_and_a_start_id_of_a_running_daemon_answer_at_once
- test_a_label_still_ending_at_the_bound_fails_the_start_with_its_words: L1
- test_a_state_moxi_cant_read_fails_at_the_bound_never_ok[frozen, None]
- test_a_failed_read_of_the_label_waits_and_loads_one_that_goes
- test_an_unknown_state_of_a_label_that_goes_is_loaded_again

Changed tests:
- test_a_start_during_a_bootout_by_hand_waits_and_loads_the_plist_again: an ending label that goes in time is bootstrapped again; it now also counts one label read.
- test_a_bootstrap_refused_with_exit_5_while_the_label_stays_is_already_loaded is replaced by the at-once test above. Under the new rule a label still listed at the bound is no longer "already loaded".
- `test_units_fence.py`: one build row for `print gui/501/moxi.a.b`, and two refusals (`system/…`, and two arguments).

Without the fix, 15 of the new and changed tests fail: all of the above apart from the three that pass at the base too (the failed-read, unknown-gone and refused-second ones). The L1 test is among the 15.

`test_units_load_again.py::test_a_turn_on_told_already_loaded_keeps_the_mark` passes unchanged. Its fake now says `running`, so the enable answers at once.

### Runs (cloud sandbox, Linux, 4 cores, -n 2)

| Run | Result | Time |
|---|---|---|
| Touched files: units_launchd, units_load_again, units_fence | 244 passed, 8 skipped | 5.3 s |
| Whole packages/moxi at the tip (detached, so the person-at-a-terminal tests run) | 8146 passed, 12 failed, 205 skipped | 271 s |
| Five repeats of the waiting tests (`-k` over 33 tests of units_launchd and units_load_again) | 33 passed each time | 2.4 to 2.7 s |

- **The 12 failures at the tip:** `test_install_person.py` (10) and `test_terminal_walk.py` (2), the same as in the first builder's report.
  - At the base, also detached, those two files gave the same 12 failures with the same names (checked with diff).
  - In the foreground at the tip, under a claude process, both files pass: 433 passed, 50 skipped.
  - So they come from this sandbox and are not this fix.
- `tests/test_contract.py` ran in the whole run.
- **Checks:**
  - `ruff check` on the touched files: pass.
  - `moxi-dev check --only names packages/moxi`: exit 0.
  - `--only lint packages/moxi`: sync pass, lint pass, exit 0.
  - `moxi-dev check --static`: exit 0, with tags, refs, names, ruff, release, pronouns, machine, times, reads and starts passing. For this run the local `main` ref was pointed at the round base 0ea338773 and then put back at 1395e2aa1; nothing fetched or pushed.
- **Browser tests:** packages/moxi has none.

### Citations moved

None.

### Decisions

1. **The fence's `print` takes one label as well as the domain.** I chose this over a new verb, so the pinned launchd verb set is unchanged. The command is read-only.
2. **Which command the failure's words give for starting it.** They name `launchctl bootstrap gui/<uid> <plist>`. `_load` knows only the label and the plist, and that command is exact for every caller (start, enable, start_id, an install's load).
3. **A domain read that fails during the wait** still returns the refused bootstrap, which is a failure. That is unchanged from B1.

### Commit-step notes (no skill here)

- Without the commit skill, I followed CONTRIBUTING.md's ways and the repo's log style: a short subject, a plain body, `[skip ci]` last.
- There is no `moxi repo rules` and no Commit-Check trailer.
- No new public name: `LOADED_STATES` and `_label_state` live in the private `_launchd` module.

## The cloud session

**The notes copy**
- It was at /home/user/moxi-notes, beside the checkout: 762M, 36,765 files (counted with find, `.git` included). Its clone time can't be told from here.
- Files read, all in notes/designs/launchd-install-again:
  - cloud-prompt-lia-b1-f1-fix.md
  - cloud-brief-lia-b1-f1-fix.md
  - verify-b1-lia-b1-vb1.md
  - b1-build.md
  - launchd-state-probe.txt
  - launchd-crash-probe.txt
- Not read: the probe scripts (.sh); their output files were enough.
- Files I was sent to that were missing: none. The comms messages and logs on the lead's computer that the brief cites were not needed; I went on from the brief's text.

**What this session could not do that a builder on the lead's computer does**
- The rounds commands (claim, next, check, merge-target, finish, switch). No switch was added.
- The test machines: mini-2 (Windows), mac-1 and mac1-vm (macOS), mini-1. There was also no vm-suite.sh or vm-static.sh: the suite and the static check ran here.
- The commit step's `moxi repo rules` and its Commit-Check trailer.
- The skills: commit, and the rounds skills.
- The live proof on a Mac.

**Installs and workarounds**
- uv `native-tls`, a `checker` user, uv and the CA bundle copied, the checkout chowned: under 1 minute.
- tini from apt: about 20 s.
- `moxi-dev check --static` reads the local `main`, which has moved past the round base. I pointed it at the base for the one run and then put it back: no extra time.
- No Playwright symlink: the moxi package has no browser tests.

**Times (UTC)**
- First command 10:24:43. Fix pushed 10:41:49. The report push follows at about 10:43.
- Test and check runs took about 11 of the roughly 18 minutes:

| Run | Time |
|---|---|
| Whole suite | 4.5 min (while lint and names ran beside it) |
| Base run of the two red files | 1.4 min |
| Static check | 3.1 min |
| Targeted runs and repeats | about 1 min |

**Tokens** (at 10:41:54 UTC, from /root/.claude/projects/-home-user/<session>.jsonl, each message id counted once)

| Figure | Count |
|---|---|
| input_tokens | 100 |
| cache_read_input_tokens | 5,231,036 |
| cache_creation_input_tokens | 100,746 |
| output_tokens | 24,746 |
| requests | 53 |

## Hand-in

state: done
left: none
owed: a Windows run of the touched files on mini-2: `uv run --locked python -m pytest packages/moxi/tests/test_units_launchd.py packages/moxi/tests/test_units_load_again.py packages/moxi/tests/test_units_fence.py -n 2`
owed: a macOS run of the same files on mac-1 (or mac1-vm): `uv run --locked python -m pytest packages/moxi/tests/test_units_launchd.py packages/moxi/tests/test_units_load_again.py packages/moxi/tests/test_units_fence.py -n 2`
owed: the real-launchctl rows on a Mac: `MOXI_TEST_REAL_SUPERVISOR=1 uv run --locked python -m pytest packages/moxi/tests/test_units_launchd.py -k proof`
owed: the scoped cloud check by the queue: `moxi rounds check moxi/launchd-install-again B1 --wait`

L1 and L2 are fixed in `2ab225f66` by the lead's one rule: a refused bootstrap reads the label's own state. Its tests are green. The 12 reds come from the sandbox and are red at the base as well. The live four-part proof on a Mac is a job behind this pass, as the lead note says, so it is not listed here. Per the repo's lines, I hand in rather than finish; the lead queues the finish.
