# B1 build: 5 small fixes of comms

Branch `claude/cloud-build-fxc2-b1`, from base `5de951b9426803350347e05169db523fd9cf1114`. Built in a cloud session, not on the lead's computer: see "The cloud session" below. No slice was committed on the branch before this build, and the round folder had no b1-build.md.

## Slice 1 (B1): the fixes of small-fixes.md

Commits, in order: `2bfd2fd2` (fix 1), `2d0dcd31` (fix 4), `930b92dd` (fix 5). Fixes 2 and 3 have no commit. None of the fixes names another under `after:` in this round, so I took each one when its cause was clear.

One line a fix:

- **comms-right-panel-entry-names-no-icon: made.** `2bfd2fd2`.
- **comms-roster-card-boxes-read-one-by-one-while-the-page-moves: left out. Its fix is already at base.** No commit.
- **comms-words-test-thread-message-never-appears-in-firefox-by-chance: left out.** Firefox can't run here. No commit, and the test stays as it is.
- **comms-steer-word-check-test-red-on-windows: made.** `2d0dcd31`. The cause was found here, and the fix is proven with a delay probe.
- **comms-refused-bind-test-red-on-windows: made.** `930b92dd`. The cause was read from the code and the CI log. The Windows proof is owed.

### Fix 1: comms-right-panel-entry-names-no-icon (`2bfd2fd2`)

- **Built.** Comms' `panel-feed` entry in `packages/comms/src/moxi_comms/module.py` now names `"icon": "mail"`. That is the envelope of the shell's icon set (`packages/ui/web/src/icon.ts`), and its button in the collapsed right strip draws it. Rounds' entry names `round` and the launcher's names `time` in the same way.
- **Another file, and why:** `packages/comms/tests/test_page.py` gets a test, `test_the_panel_feed_fills_home_s_right_side_with_an_icon_of_its_own`. The fix's text names no test. This one pins the entry as Rounds' own module test pins its entry, and it runs the entry through the shell's `snapshot.check_components` so that the icon is kept. It fails with the icon taken out: I checked by stashing module.py. `packages/comms/CHANGELOG.md` gets one bullet, as CONTRIBUTING asks of any change to a package.
- **Tests:**
  - `test_page.py`: 66 passed at -n 2.
  - `moxi-dev check --only names packages/comms`: rc 0.
  - ruff on both files: clean.
- **Lead's other machines:** no Windows or macOS question. The lead runs `test_page.py` there.

### Fix 2: comms-roster-card-boxes-read-one-by-one-while-the-page-moves (left out: already at base)

- **What I found.** The fix is already in the base. Commit `fa16e414`, "comms: Measure roster cells together in the phone layout", 2026-12-28, merged into main with fixes-comms-1 (`885ed1f6`). It does what the fix asks:
  - it waits by a condition (`expect(critic.locator(".c-state")).to_have_css("grid-column-start", "1")`) until the card has settled at 390 px;
  - then it reads the three boxes in one `evaluate`.
- **The sighting.** The red came from batch 1082 on 2026-12-28. Its line 472 assertion reads the form before that commit: three `bounding_box()` calls.
- **Trying to make it fail (Chromium, under load).** Each run was the test's two parameters, with busy-loop CPU burners on this 4-core machine:
  - base form, 4 burners: 15 of 15 passed;
  - base form, 8 burners: 10 of 10 passed;
  - the pre-fix form, the three reads, with no settle condition, 8 burners: 15 of 15 passed. I copied it back from `fa16e414^` for these runs only and restored it after.
- **Which it is.** I could not make either form fail here, so I can't say from a run which of a settling page, a scroll or a redraw it was. The red's numbers were name at y 653.5 and state at y 258.5, the same x and width. That fits two reads taken while the row moved. It does not fit a card laid out with its state above its name: every run here read the card stacked.
- **Page fault?** None seen. No run showed the state above the name.
- **Decision.** I left the test as it stands at base, because the asked change is already there. Nothing is committed for this fix. The lead may want to close it as made by `fa16e414` rather than send it back (`moxi rounds fix back` or the round's own close).

### Fix 3: comms-words-test-thread-message-never-appears-in-firefox-by-chance (left out: no Firefox here)

- **What I could run.** The sighting is Firefox only, and the cloud prompt rules Firefox out here. In Chromium I ran `test_words_in_unread_messages_thread_and_reply[12-hour-390-local]` 50 times under 4 CPU burners: 50 of 50 passed.
- **What I read.**
  - `packages/comms/web/src/page.ts`, `#mailPart`, `#threadPart` and the thread's set-up in `updated()`.
  - `packages/comms/web/src/thread-model.ts`, `ThreadReads`.
  - The thread is made when the row's `All mail with` opens. It reads its first window at once and draws its messages when that read answers.
  - Both messages were stored, and set to `in_digest`, before `visit()` loaded the page again. So the test sends nothing into a page that isn't listening.
  - I found no read that is skipped. There is one thing that would leave the thread empty: a first read that fails. That shows `The thread can't be read: …` and is read again only at the next mail event. But nothing here shows that this is what happened in Firefox.
- **Decision.** The fix's own rule: one that can't be made to fail in 50 Firefox runs is left as it is. I could make no Firefox run at all, so the cause is not established and the test is unchanged. The 50 Firefox runs are owed; their command is in the Hand-in.

### Fix 4: comms-steer-word-check-test-red-on-windows (`2d0dcd31`)

- **The cause, from the job log and from runs here.** The log is `gh api repos/codemanethan/moxi/actions/jobs/162319646477/logs`, run 52470110783, other (windows-latest, group-1). The one field that differs is the recipient's `cold_at`: `{'qualified': 'coder@proj-a', 'delivery': 'live', 'cold_at': 1798533601.0}` on one side.
- **How cold-at is made.** `sending._cold_at` makes it as `floor(t_ask - age_s + ttl)`. `t_ask` is the verb's clock, read before the daemon's session read. `age_s` is the daemon's `now - last turn`, read a moment later. So `cold_at = floor(last + ttl - δ)`, where δ is the lag between the two clocks.
- **Why two checks differ.** When the last turn's fraction of a second lies between the first check's δ and the second's, the floors are a second apart. A probe here printed each answer's age and time. It showed δ of a few ms on this machine, against a last-turn fraction near 0.02 s, so the window is narrow here. A slow runner widens it. That fits a red seen only on GitHub's Windows.
- **Proof.** I wrapped the daemon's `_session_query` so that the second check's read starts 1.1 s later, as a probe that was not committed:
  - the old assertion failed 3 of 3;
  - the new one passed 3 of 3.
- **Built.** `packages/comms/tests/test_steer_word.py`, test `test_a_check_that_asks_to_steer_answers_what_it_answers_without`:
  - It compares every field of the two answers exactly, except `steers` (as before) and `cold_at`.
  - It asserts that each recipient has a cold-at in both answers.
  - It asserts the two are within the time the two checks took, by `time.monotonic()`, plus the floor's one second.
  - That bound is what the code promises: δ of each check is no longer than the checks took.
  - A steer that changed the reading (a wait reading, `-`, or None) would still fail it.
- **Decision (minor):** see the decisions below.
- **Tests:**
  - the whole of `test_steer_word.py` 5 times at -n 2: 67 passed each time;
  - ruff: clean;
  - names: rc 0.

### Fix 5: comms-refused-bind-test-red-on-windows (`930b92dd`)

- **The cause, from code read here.** The log is job 162319646499, every-os (windows-latest, comms): `assert 'A new one has bound launched again' in ''`. The prompt said nothing at all.
- **How the note is written.** On Windows the wrapper's new adapter makes the line itself as a note, `respawn.NOTE`, in the session's directory. `respawn.note_writer` writes it from `say(BOUND)`. In `claude_adapter.serve`, `say(BOUND)` runs only after `adapter.start()` has registered, and the daemon holds the binding from that register.
- **The race.** The test waited for `binding(rig) is not None`, then prompted. A prompt between the register and the note finds no note. The adapter isn't gone, so it says nothing: an empty answer, as the log shows.
- **Built.** `packages/comms/tests/test_claude_launch.py`: before that prompt, the test waits for `session.sessions_dir() / sid / respawn.NOTE` to exist. That is the condition the sibling test `test_on_windows_the_wrapper_replaces_a_killed_adapter` already waits on. No sleep and no longer bound.
  - Earlier in the test only `respawn.REFUSED_NOTE` is written (each refused bind), so the wait can't be met early.
- **Tests here.** The test is skipped off Windows. `test_claude_launch.py` gave 70 passed and 5 skipped (the Windows ones) on Linux. ruff and names are clean.
- **Owed.** Proof that it fails without the fix and passes with it on Windows can't be made here. It is owed on mini-2, with the command in the Hand-in.

### The whole suite and the checks

Ran in this sandbox on Linux, at the tip `930b92dd`, by the cloud prompt's runner: user `checker`, `tini`, `timeout -s INT -k 30`, at most -n 2, one run at a time.

- **The whole comms suite**, `uv run --locked python -m pytest packages/comms -q -n 2`: 8896 passed, 76 skipped, in 773 s. It ran as one run under a 3000 s bound, because it fits. The skips are the Windows and macOS tests, and those that need what this sandbox lacks.
- **Comms' browser tests in Chromium**, `-m browser -n 2`, one run a file: 135 passed and none failed. By file:
  - home_desk 8;
  - home_mail 9;
  - launch_facts 6;
  - page 64 (246 s);
  - project_facts 5;
  - project_leads 4;
  - roster 21;
  - roster_without_cache 1;
  - send_block 5;
  - session_where 8;
  - words 4.
- **Fix 2's and fix 3's repeats** under load are in their sections above. All of them passed.
- **`uv run --locked moxi-dev check --static`**: rc 0.
- **`uv run --locked moxi-dev check --only lint`**: rc 1. The one refusal is moxi-dev's own: `tests/test_kit.py:960:12: DEP001 '_wmi' imported but missing from the dependency definitions`.
  - This build changes no file of moxi-dev, so the refusal is the same at base.
  - `_wmi` is a Windows-only stdlib module, so on Linux deptry likely reads it as missing. I did not confirm that on Windows.
  - Comms' own lint passed: its import contracts, and deptry outside and inside tests.
  - I left it alone: it is outside the files this build touches.
- **`uv run --locked moxi-dev check --only names packages/comms`**: rc 0 before each commit. ruff was clean on every file touched.
- **The check.** I ran no `moxi rounds check`; the lead or the queue sends the tip.

### What the next slice must know

There is no next slice. Two things are for the lead:
- Fix 2 is already in the base.
- Fix 3 needs Firefox runs before anything is decided.

## Decisions the design left open

This round has no design file. The fix texts are its scope.

1. **Fix 1's glyph is `mail`.** Minor. The set has no comms-specific glyph, and the envelope is the one that reads as messages. It forecloses nothing: the name is one string in module.py.
2. **Fix 4 bounds the cold-at, rather than pinning both clocks.** Minor.
   - Pinning both clocks would mean faking the daemon's session answer, as `test_verb_held.py` does, and that would stop the test reading the daemon's real answer.
   - The cold-at itself stays pinned in `test_verb_held.py`.
   - This test now says that steering doesn't change it, beyond the two clocks' moments.
   - It forecloses nothing.
3. **Fix 2 has no commit, because base already does what it asks.** Minor. I added no further change, such as a wait for the roster's redraw, because nothing here showed one was needed.
4. **Fix 3: unchanged.** Minor. It follows the fix's own rule for a red that can't be made to fail. No Firefox was available.

No new setting, no switch and no deploy step.

## The cloud session

### The notes copy

- **Where it was.** `/home/user/moxi-notes`, beside the checkout `/home/user/moxi`. Size by `du -sh`: 740M, with its `.git`. It has 35497 files outside `.git`. I can't tell how long its clone took: it was there before my first command.
- **Files of it I read:**
  - `notes/designs/fixes-comms-2/cloud-prompt-b1.md`
  - `notes/designs/fixes-comms-2/brief-b1-build-1.md`
  - `notes/designs/fixes-comms-2/base-b1-1.md`
  - `notes/designs/fixes-comms-2/small-fixes.md`
  - `notes/designs/fixes-comms-2/lead-notes.md`
  - `notes/designs/fixes-comms-2/slices-b1.txt`
  - `notes/designs/fixes-comms-2/round-note.md`
  - the L147 finding of `notes/designs/ui-side-panels/render-b11-2.md`, which fix 1 names.
- **Files I was sent to that were not there:**
  - `b1-build.md` in the round folder. It doesn't exist, which means no earlier sections, so I could go on.
  - The frozen design the brief's lines name. This round, a fix flow, has none, and small-fixes.md is its scope, so I could go on.
  - The commit skill and the module-shaping skill, which are not here: see below.
  - The lead's logs and comms message `comms:4611686018427469428` and the others the fixes cite. I went on from the fix texts, and from the GitHub job logs of run 52470110783, which opened through `gh api`.

### What this session could not do that a builder on the lead's computer does

- **The rounds commands** (claim, next, check, merge-target, finish, switch): not run, because there is no round store. No switch was added.
- **Windows (mini-2) and macOS (mac-1) runs:** none. They are owed: see the Hand-in.
- **Firefox and WebKit browser runs, a render set, and a look at a render's picture:** none made.
- **The commit skill's step** (`moxi repo rules` and its Commit-Check trailer): not run. Commits carry the repo's subject-and-body form, no trailers, with `[skip ci]` as the last line.
- **Skills:**
  - Without the commit skill, I followed CONTRIBUTING and the repo's log for the form.
  - Without the module-shaping skill: nothing in this build adds or moves public surface. The one module.py change is an icon string in an existing entry.

### What I installed or worked around

- **The runner (about 1 min):**
  - uv's `native-tls = true` in `/etc/uv/uv.toml`;
  - the user `checker`;
  - uv and the CA bundle copied to `/usr/local`;
  - `tini` from apt;
  - `safe.directory` for the checkout.
- **Playwright (about 1 min).** It asks for the Chromium revision 1248, and the sandbox has 1243. I symlinked `/opt/pw-browsers/chromium-1243` and `chromium_headless_shell-1243` to the 1248 names under `/home/checker/.cache/ms-playwright`. It ran cleanly.
- **Bounds (about 2 min lost).** Foreground commands here stop at about 2 min, not 10, so long runs went into detached `setsid nohup` runs with logs under `/home/checker`. One early load loop's CPU burners outlived it by design. They had their own 1500 s `timeout` and ended on their own. Nothing of mine still runs.
- **The CI job logs.** `gh api` first answered HTTP 502 and worked on the second try.

### Times (UTC, 2026-12-29)

- **First command:** 17:44:23.
- **Last push:** 19:08, the push of this report's commit (the code's last push was at 18:05).
- **Test and check runs:** about 70 min of the session's wall time.
  - the fix 2 and fix 3 load loops: about 40 min;
  - the comms suite: 13 min;
  - comms' browser tests: 8.5 min;
  - static and lint: 4 min;
  - names checks and single runs: about 6 min.

### Tokens

From `/root/.claude/projects/-home-user/93881b34-987f-58fb-8173-92e27a1ba6c5.jsonl`, summed once per message id at 19:06:58 UTC:
- input_tokens 228
- cache_read_input_tokens 14568682
- cache_creation_input_tokens 143616
- output_tokens 43171
- requests 121

## Hand-in

state: done
left: fix 2, comms-roster-card-boxes-read-one-by-one-while-the-page-moves: no commit; its change is already at base in fa16e414; Chromium under load passed 25 of 25 at base and 15 of 15 with the old three reads; the lead closes it as made or sends it back: moxi rounds fix back moxi comms-roster-card-boxes-read-one-by-one-while-the-page-moves --reason TEXT
left: fix 3, comms-words-test-thread-message-never-appears-in-firefox-by-chance: not changed; no Firefox here; 50 Chromium runs passed; owed 50 Firefox runs: for i in $(seq 50); do uv run --locked python -m pytest packages/comms/tests/test_browser_words.py -m browser --ui-browser firefox -q -k "12-hour-390" || break; done
left: fix 5 on Windows, that the refused-bind test fails without 930b92dd's wait and passes with it: on mini-2, uv run --locked python -m pytest packages/comms/tests/test_claude_launch.py -q -k test_on_windows_a_refused_bind_starts_nothing_and_a_freed_name_binds_at_the_next_prompt  (five times, with -n 2, as the brief asks of a test that waits on a process)
left: fix 4 on Windows: on mini-2, uv run --locked python -m pytest packages/comms/tests/test_steer_word.py -q -n 2  (five times)
owed: Windows and macOS runs of each changed test file: packages/comms/tests/test_page.py, packages/comms/tests/test_steer_word.py, packages/comms/tests/test_claude_launch.py: uv run --locked python -m pytest <file> -q -n 2, on mini-2 and on mac-1
owed: Firefox and WebKit runs of comms' browser tests: uv run --locked python -m pytest packages/comms -m browser -n 2 --ui-browser firefox, and the same with --ui-browser webkit
owed: a render set for the right panel's strip with Comms' new glyph, the page of finding L147 (ui:#agents and ui:#moxi-side-right, collapsed right strip), and a look at it; no test marked render was added: the change is an icon name in module.py, and comms' pages are unchanged
owed: moxi rounds check of the tip, by the lead or the queue; the finish is queued by the lead

Three fixes are made:
- fix 1 in 2bfd2fd2: Comms' right-panel entry names the icon mail;
- fix 4 in 2d0dcd31: the steer check's cold-at is compared within the time between the checks, because it comes from two clocks;
- fix 5 in 930b92dd: the Windows refused-bind test waits for the new adapter's note before the prompt that reads it.

Two fixes have no commit, with what I found in their sections:
- fix 2 is already in the base;
- fix 3 couldn't be run in Firefox here.

The comms suite and comms' Chromium browser tests pass at the tip. `--static` passes. `--only lint` refuses one line in moxi-dev's tests. This build touches nothing of moxi-dev, so that refusal is the same at base. Nothing is uncommitted in the tree except this report, which is its own commit.
