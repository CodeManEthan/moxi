# B1 build: an old session's relaunch waits three minutes for a person

Branch `claude/cloud-build-ocr3-b1`, base `057dfbb1106e760b3cced5c04c42d7cb19e023ba`.
One slice, the whole stage. Built in a cloud session; see "The cloud session" below.

## Slice 1: the figure and its words

**Commit:** `6e46b113fa13c59684fb3a8418638e1d3d0c1db6`, "launcher: hold an old session's
relaunch three minutes for a person". One package, the launcher; four files.

**What it built**

- `packages/launcher/src/moxi_launcher/oldcode.py`: `OLD_PERSON_S = 180.0` (was 600.0).
  Nothing else in the file changed: the module's docstring, the constant's comment and
  `person_s`'s docstring name the constant and no figure. `job.py`'s comments (lines 43
  and 909) name `oldcode.OLD_PERSON_S` and no figure, so `job.py` is not touched.
  `max(setting_s, OLD_PERSON_S)` and `OLD_WAIT_S` are as they were.
- `packages/launcher/tests/test_relaunch_old_code.py`:
  - the pin: `oldcode.person_s(120, old=True) == 180` (was 600);
  - the arm's words for an old session: `"3 minutes"` (was `"10 minutes"`);
  - `test_a_persons_turn_holds_an_old_session_three_minutes_from_its_end` and
    `test_a_clients_activity_holds_an_old_session_three_minutes` (both renamed from
    `..._ten_minutes...`): an old session is held at 2.5 minutes and goes at 4 (was 9 and
    11); a current one is held at 1 and goes at 3, as before;
  - `test_a_clients_activity_at_the_exit_dialog_is_held_by_the_same_window`: the client's
    activity is 2.5 minutes old (was 9), so an old session is still held and a current one
    still goes;
  - `test_a_session_that_turns_old_while_the_job_waits_waits_as_an_old_one`: still held at
    2.5 minutes (was 3, which is now the limit), goes at 4 (was 11).
  - Not changed: the test of a longer setting (15 minutes), and the tests of the hour for
    quiet (16 and 61 minutes).
- `packages/launcher/README.md` (the paragraph on a self relaunch whose session reads old,
  near line 2507): "holds it 3 minutes" (was "10", with "minutes" on the next line).
- `packages/launcher/CHANGELOG.md`: a new bullet at the top of Unreleased. It says the wait
  is 3 minutes where it was 10, that the same 3 minutes holds after a client's use of the
  session and at the exit dialog, and that a longer `relaunch.person_s`, the normal 2
  minutes and the hour for quiet are as before. The entry near line 630 that says 10
  minutes of its own version is word for word as it was.

**Words made from the figure.** The only text for a person or an agent that states this
window is the arm's text in `relaunch.py` (near line 236), made by `_span` from
`oldcode.person_s`: it says "3 minutes" with no edit, and the test
`test_the_arm_names_the_person_window_the_job_will_wait_by` holds the new words. No
"10 minutes" for this window was written by hand in code; the two by hand were the README
sentence and the tests' names, both now three.

**Places looked at and left** (each states something else):

- `oldcode.py:44` `OLD_WAIT_S = 3600.0`: the hour for quiet, not asked.
- `outside.py:25` `SUBAGENT_RECENT_S = 600.0`: how recent a subagent's work counts.
- `children.py:204` `hold_s` high bound 600, and `test_children.py:224`: a child's hold.
- `start_count_page.py:60` `KEEP_S = 600.0`, `README.md:5863` "ten minutes",
  `test_page_start_count.py:343`, `test_page_joiner.py:440`: the page's count cache.
- `memory_words.py:113` "within ten minutes", `test_memory_rules.py:47-109`: memory growth.
- `web/src/tools.ts:13` and `README.md:5483`: the `New` mark of a launch in the browser.
- `README.md:223`: a model request in the last 10 minutes (the quiet rule).
- `CHANGELOG.md` old entry (near 630): its own version's 10 minutes, kept.
- `test_queue_stop_end.py:456-1211` (`idle_s` 600, "10 minutes"), `test_queue_stop_counts.py:608`:
  the queue's hand-in step and wall clock.
- `test_tick.py` (`write_bounded(600)` and the like, and `..._within_ten_minutes_then_hourly`
  at 3443), `test_queue.py:992-1138`, `test_queue_replace.py:268-555`, `test_rotation.py:114-116`,
  `test_forkbase.py:1253-2006`, `test_job_cap_live.py:153`: wall-clock and run limits.
- `test_watch.py` (`NOW + 600`), `test_live_timer_asks.py:78`, `test_recycle.py:1111`,
  `test_exits.py:730` (`idle-10-minutes`): the watch's and the cache's clocks.
- `test_synthetic_end.py:204,252`, `test_doctor.py:919`, `test_scratch.py:609,1002`,
  `test_quiet.py:354-357`: ages of made-up records.
- `test_settings.py:42,328`, `test_presets.py:2411`, `test_page_launch.py:905`,
  `launcher_page_kit.py:62`: `page.launch_wait_s`, `limit_wait_s`, a cookie's life, a kit's stay.
- `test_muse.py:107-153` (model steps), `test_memory_read.py:67`, `test_page_waits.py:674-679`,
  `test_page_start_count.py:123,180` (file sizes), `test_browser_*.py` (`timeout(600)`, a
  600 px viewport, a row's age): not times of this window.
- Outside the launcher: `OLD_PERSON_S` and `oldcode.person_s` are read nowhere else. 52
  other files in the repo say "10 minutes" or "ten minutes"; none of those lines is about a
  relaunch or old code (searched with the line break between the figure and "minutes" too).

**Tests** (all at `6e46b113`'s tree; Linux, Python 3.12, at most `-n 2`, one run at a time):

- `packages/launcher/tests/test_relaunch_old_code.py`: 97 passed.
- The launcher's whole unit suite (`uv run --locked python -m pytest packages/launcher/tests -n 2 -q`):
  **14,668 passed, 14 skipped**, 683.66 s. The run was detached, so the tests that need a
  terminal with no harness above them ran. The 14 skips' reasons were not listed (`-q`).
- The launcher's browser tests in Chromium (`-m browser -n 2`), all 35 `test_browser_*.py`
  files in four parts by file: 142 passed (685 s), 176 passed (597 s), 110 passed (478 s),
  110 passed (385 s): **538 passed, 0 failed**.
- The changed test file five more times under `-n 2` (its tests wait on a job process):
  97 passed each time (9.9 to 10.5 s). No red test at any point, so nothing to compare
  with the base.

**Checks**

- `uv run --locked moxi-dev check --only names packages/launcher`: exit 0.
  (`--package launcher` can't be combined with `--only`; the path form was used.)
- `ruff check` on `oldcode.py` and `test_relaunch_old_code.py`: passed.
- `uv run --locked moxi-dev check --static`, at the commit: tags, refs, names, ruff, release,
  pronouns, machine, times, reads, starts all pass; exit 0; 226.6 s.
- `uv run --locked moxi-dev check --only lint`: **exit 1, `lint fail (moxi-dev)`**; every
  other package passes, the launcher included (import rules kept; deptry clean over 138
  and 272 files). The one finding: `packages/moxi-dev/tests/test_kit.py:960:12: DEP001
  '_wmi' imported but missing from the dependency definitions`. This build touches no file
  of moxi-dev (`git diff --stat` of the base against the tip names four launcher files), so
  it is the same at the base; I did not run the check at the base a second time. `_wmi` is
  a standard-library module on Windows only, so this may be this Linux sandbox's deptry
  and not the lead's computer. Not mended: not a file this build touches.

**What a next slice must know:** there is none; the stage is one slice.

## Decisions

- **The figure stays a constant** (as the lead's note says). Weight: none; forecloses
  nothing. I see no reason to make it a setting: `relaunch.person_s` already lengthens it.
- **The "goes" point of the old-session tests is 4 minutes** (the design's check suggested
  about 4). Weight: small, tests only. It shows three minutes is the limit; forecloses nothing.
- **Two test names changed** from `ten_minutes` to `three_minutes`. Weight: small. A
  finding or a `--deselect` that names the old ids would miss them; none is known.
- **The CHANGELOG entry names the client's use and the exit dialog**, as the design's check
  noted the constant covers them. Weight: small, words only.
- **No switch, no setting, no deploy step.** Nothing to record.
- **Without the skills:** the commit skill's step (`moxi repo rules`, a Commit-Check
  trailer) is not here; the commit has a subject and a plain body in the repo's style, no
  trailers, and `[skip ci]` as its last line, under this place's own git identity
  (author "Claude"). The module-shaping skill was not read: the stage adds or moves no
  public surface (no name, key, flag or command), only a constant's value, so
  CONTRIBUTING.md's rules sufficed (the CHANGELOG bullet at the top of Unreleased, no
  line changed that I didn't add).

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout. 717M (`du -sh`,
`.git` included); 34,192 files outside `.git`, 34,225 with it. How long its clone took: I
can't tell; its `.git/HEAD` and index are stamped 02:55:52 to 02:55:53 UTC, a few seconds
before my first command. Files of it I read, all in
`notes/designs/old-code-relaunch-three-minutes/`: `cloud-prompt-b1.md`,
`brief-b1-build-1.md`, `base-b1-1.md`, `design.md`, `lead-notes.md`, `design-verify-1.md`,
`round-note.md`, and `b1-commission.txt` (only compared with the brief's block: the same,
plus four closing lines). Not read: `queue-ocr3-b1-vb1.md` (the checker's brief) and
`versions/design-v1.md` (the base brief holds it). Nothing there was changed.

Files I was sent to that were not there:
- `b1-build.md` in the round folder (the brief: "their sections in b1-build.md"): not
  there, and no commit was on the branch past the base, so nothing was owed from it. Went on.
- "The earlier stages' build reports": the round has one stage; none exist. Went on.
- The module-shaping and commit skills: not in this session. Went on; see Decisions.

**What this session could not do that a builder on the lead's computer does**
- The rounds commands (claim, next, check, merge-target, finish, switch): not run; there is no round store. No switch was to be recorded.
- The test machines (mini-2, mac-1, `moxi remote run`): none; Windows and macOS runs are owed below.
- The commit step (`moxi repo rules` and its Commit-Check trailer): not run; committed by hand, no trailers.
- Skills (commit, module-shaping): not here; CONTRIBUTING.md read whole in their place.
- Firefox and WebKit browser runs, a render set, a look at a render test's picture: not tried.
- The report goes to `CLOUD-REPORT.md` in the moxi branch, not to the round folder.

**Installed or worked around** (times as measured)
- uv's `native-tls = true` in `/etc/uv/uv.toml`, the user `checker`, uv and the CA bundle copied, the checkout's owner, git's safe.directory, tini by apt: 5 s together.
- The first `uv run` built the workspace's venv: about 6 s before the first test ran.
- Chromium: Playwright's driver asks for revision 1248; the preinstalled one is 1243. Symlinked `/opt/pw-browsers/chromium-1243` and `chromium_headless_shell-1243` as `chromium-1248` and `chromium_headless_shell-1248` (and `ffmpeg-1011`) under `/home/checker/.cache/ms-playwright`: under a minute, and all 538 browser tests ran on it.
- `moxi-dev check` commands ran with HOME, MOXI_HOME, the XDG folders and MOXI_ANCHOR_HOME inside `/home/checker/scratch/home`, the null keyring, and uv's cache kept in `/home/checker/.cache/uv`: a wrapper script, a minute to write.
- Runs over 10 minutes (the unit suite, the browser parts, the lint check) were started detached with their logs under `/home/checker` and waited on. Nothing of mine is still running.
- `--only names --package launcher` is refused by the tool; one retry with the path form (under a minute).

**Times (UTC, 2026-12-29).** First command 02:55:56. The slice's commit was pushed at
about 03:09:10. This report is committed and pushed last, a few minutes after 03:52. Of
about 57 minutes of wall time, about 53 were test and check runs: unit suite 11.4 min,
browser parts 36 min, five repeats 1 min, names and ruff 1 min, static 3.8 min, lint 1 min.

**Token count.** From the transcript `/root/.claude/projects/-home-user/<session>.jsonl`,
each assistant message id counted once, taken at 03:51:35 UTC (before this report was
written and pushed, so the last requests are not in it): input_tokens 63,
cache_read_input_tokens 2,635,024, cache_creation_input_tokens 71,107, output_tokens
13,184, requests 33.

## Hand-in

state: done
left: none
owed: Windows run of the changed test file: `uv run --locked python -m pytest packages/launcher/tests/test_relaunch_old_code.py -n 2` (PowerShell, on mini-2, in its own moxi-work folder)
owed: macOS run of the changed test file: `uv run --locked python -m pytest packages/launcher/tests/test_relaunch_old_code.py -n 2` (on mac-1, in its own moxi-work folder)
owed: Firefox and WebKit runs of the launcher's browser tests, if the lead wants them for a change that touches no web file: `uv run --locked python -m pytest packages/launcher/tests -m browser -n 2 --browser firefox` and the same with `--browser webkit` (the option's exact spelling is the repo's own; I did not run or check it here)
owed: a render set: none needed by this build (no page file changed); named because it can't be made here
owed: the lead's look at `moxi-dev check --only lint` on its own computer: here it fails on `packages/moxi-dev/tests/test_kit.py:960` (`_wmi`, DEP001), a file this build does not touch
owed: the commit carries no Commit-Check trailer and its author is this sandbox's identity; the lead's commit step or the merge settles that
owed: the cherry-pick or merge of `6e46b113` onto `old-code-person-three-minutes`, and the queue's check; `CLOUD-REPORT.md` (the last commit) is not part of the build and should not land on main

The stage is built in one commit, `6e46b113`, on `claude/cloud-build-ocr3-b1`.
`oldcode.person_s(120, old=True)` is 180, the arm's words for an old session say
"3 minutes", and the launcher's tests pass on Linux: 14,668 unit tests and 538 browser
tests in Chromium. The builder does not finish: the lead queues the check and the finish.
