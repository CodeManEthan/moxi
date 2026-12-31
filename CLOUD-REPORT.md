## Fix pass (acy-b1-f1)

Branch `claude/cloud-build-acy-b1-f1`, from 727622c5a1 (the first builder's tip; its files are those of feda86eecf). No merge: the brief's lead note says no merge of main, and none was made. One code commit: cf4476182 (`launcher: a yes that would have been no answer counts only with known words`). Only packages/launcher changes: `src/moxi_launcher/allow.py`, `tests/test_allow_list.py`, `README.md`, `CHANGELOG.md`.

The rule followed is design.md version 2, section 1, points 4, 6, 7 and 8, as the lead note says. That wins over the check report's suggestions and over the first builder's decisions.

### Each finding

- **L1 (blocker): fixed.** Two changes in `allow.py`.
  - The words that put off or drop join `HOLD_WORDS`, in all their forms: defer, delay, drop, forget, leave, pause, postpone, skip, held, holding, holds, and their -s, -ed and -ing forms, with forgot, forgotten, left and postponement. "hold off" is covered by hold, holds, holding and held. "put off" is a new `PUT_WORDS` set (put, puts, putting): any of these with an "off" at most two words after it says wait ("put off", "put it off", "putting that off"). `says_wait` reads both, so the new words hold for every yes, the eight old words included.
  - Point 7 replaces the `CONDITIONS` list (which B1 added, so the base loses nothing). A yes has to pass a new check, `_unsafe`, wherever the eight words alone would have read no answer. That is when its first word isn't one of `YES_WORDS` (it opens with a new yes word or phrase, or with an opening word), or when a phrase of `HARMLESS` was taken out of it (`_as_before`). In those cases every word has to be a known one (`_known`): a yes word or phrase, an opening word, a harmless phrase (already taken out), or one of the new `SAFE_WORDS` (point 7's list, with one word taken off; see below). Any other word, or a question mark anywhere, and the reply is asked again. `verdict` and `_unclear` both use `_unsafe`, so the door's reply, a chat's quoted words, a `--said` quote and a typed yes all read the same way.
  - Every sentence of L1 is now asked again by all four roads. So are those of L2 ('sure, as long as tests pass', 'sure, when the tests pass', 'sure, provided it is green', 'approved pending review'), point 7's examples, and L3's 'sounds good? thanks' (a question mark anywhere).
- **L4 (minor): fixed in this pass's commit message**, as the lead note asks; no old commit is rewritten. The message says the eight words read as before but for the words that put off or drop. That is true in the code: `_as_before` keeps the base reading for a reply that starts with one of the eight words and holds no harmless phrase. The only change for such a reply is the new hold words. The CHANGELOG line says the same.
- L2 and L3 were no-action in the check; the same rule now settles them (above). M1 (D2) stays built, and Q2 (a chat's yes with quoted words the lists don't know still counts) stays as it is. The table's UNKNOWN rows still count behind a chat's yes.

### The safe words, pair by pair

`SAFE_WORDS` is point 7's list less **"then"**. I went through the pairs. "then" makes a pair that reads as a wait: "sure, by then" (by that later time), "start it then" or "go ahead, then launch" (afterwards). No other pair of the list reads as a no or a wait to me. "for now" is still a yes now. "can you" and "is it" can ask, but they say neither no nor wait. So "sure, then" is asked again; "ok then" still counts, because it starts with one of the eight words. The test `test_no_yes_followed_by_two_known_words_reads_as_a_no_or_a_wait` takes every yes word and phrase followed by every ordered pair of the safe words, bare and behind "no problem," (about 56,000 replies). Each has to read as a yes, both by a door and as quoted words. The test also checks that no safe word is a hold, no or put word, or "off" or "then".

### The sentences, README and CHANGELOG

- `CLEAR_YES` now says a yes that "also says no, wait or put it off, asks something or sets a condition or a time" isn't counted. `NOT_READ` and `SaidNotYes`'s hint now say "sets a condition or a time". `NOT_PLAIN` is unchanged. All of them still name "yes, no problem".
- README: point 4 lists the put-off and drop words and says they hold for every yes. Point 7 is the known-words rule, with the list and examples. A new point 8 says the eight words read as before but for those words. The chat paragraph refers to point 7.
- CHANGELOG: the Unreleased line says the same in plain words.

### Tests (packages/launcher/tests/test_allow_list.py)

- `READINGS` gains 42 rows: 33 asked again and 9 that count. Those asked again: every sentence of L1, "yes, skip it", "ok, postponed", "yep, leaving it", "yes, put it off", "okay, we're putting that off", "yeah, hold off", "yes, forgot it", every sentence of L2, point 7's examples, "sounds good? thanks", "yes, no problem?", "sure, then", "um, yes, launch the reader" and "looks good to me" (see Q1 below). The rows that count: "sounds good, thanks", "go ahead and launch it", "sure, go ahead now, thank you", "fine by me", "yes, no problem, launch this one", "I approve this session", "yes, launch the reader for the notes design" and "ok, run it in the other pane". Two rows changed: "Yes, no worries at all" is now asked again ("at" and "all" are no known words) and "looks good to me" is asked again. The yes rows they stood for are now "Yes, no worries" and "looks good". The table goes through all four roads: `test_a_door_s_reply_reads_as_the_table_says`, `test_a_chat_s_quoted_words_read_as_the_table_says`, `test_a_said_quote_reads_as_the_table_says` and `test_a_yes_typed_in_the_session_reads_as_the_table_says`.
- New: `test_no_yes_followed_by_two_known_words_reads_as_a_no_or_a_wait` (above).
- Changed: `test_the_words_that_say_how_to_answer_name_a_clear_yes` also checks for "sets a condition or a time" and "put it off".
- Without the fix: the test file run against 727622c5a1's allow.py fails 130 tests (32 rows on each of the four roads, the pair test and the sentences test). With the fix, all pass.
- Every reply that counted at the base still counts, but for the put-off words. The base's own yes rows (`test_the_first_word_decides`, `test_a_yes_with_words_that_only_look_like_a_no_counts`, the "eight words of before" rows) pass unchanged.

### Runs (this cloud sandbox: Linux, 4 cores, as the user checker, -n 2)

- `packages/launcher/tests/test_allow_list.py` with the fix: 858 passed in 22 s. With 727622c5a1's allow.py: 130 failed, the rest passed.
- The whole launcher suite (`packages/launcher/tests`, default markers, test_contract.py included): **15634 passed, 14 skipped in 881 s**. One earlier start of it was stopped after about 2 minutes and run again: I had stashed the tree for a few seconds while it collected.
- `moxi-dev check --only names packages/launcher`: pass. `ruff check` on allow.py and test_allow_list.py: pass. (`ruff format --check` would reformat both files at the base too; it isn't the repo's style and wasn't applied.)
- `moxi-dev check --static`, with a local `main` set to the base da7565c (never pushed): every step passes but tags. **tags fail** only on CLOUD-REPORT.md (the interim notes, which name finding ids). Code, tests and docs are clean. `moxi-dev check --only lint packages/launcher`: sync pass, lint pass, exit 0.
- Launcher's browser tests in Chromium (`-m browser -n 2`, the 38 test_browser_*.py files in four parts, one after another): 148 passed in 590 s, 152 passed in 419 s, 150 passed in 615 s and 157 passed in 431 s, so **607 passed**. Playwright here asks for Chromium revision 1248 and the sandbox has 1243. It is linked under that name in /home/checker/.cache/ms-playwright, as the first builder did.
- No test was red, so there was nothing to compare against the base. No timed test was added or changed (the five repeats are not needed).
- No test machine ran anything (owed, below).

New tip: cf4476182 (the code); this report is the last commit after it.

### Decisions and questions

- **D1: "then" is off the safe words** (weight: small; it takes back no yes the base had). The lead note asks for this where a pair reads as a wait (above). A reply that starts with one of the eight words keeps its base reading, so "ok then" still counts.
- **Q1: "looks good to me" and "yes, no worries at all" are asked again**, because "to", "at" and "all" aren't on point 7's list. Neither counted at the base, so nothing is lost against it. If they should count, the list needs "to", or the harmless phrase "no worries at all". That is the lead's call; I didn't add them.
- **Q2: "left" and "leave" hold for every yes**, as point 4 says ("all its forms"). So "yes, launch it in the left pane", which counted at the base, is now asked again. That is the put-off exception the lead note allows; I name it so it is seen.
- No switch: nothing is added that is off by default, and nothing needs a step after landing. No deploy step.
- Without the module-shaping skill, I went by CONTRIBUTING.md and allow's own pattern. The new public names are two module constants, `SAFE_WORDS` and `PUT_WORDS`, each in `__all__` in sorted order. `CONDITIONS`, which B1 added, is removed: nothing outside allow.py read it, and no test named it. The helpers are private (`_as_before`, `_known`, `_unsafe`, `_KNOWN`).

## The cloud session

- **The notes copy**: /home/user/moxi-notes, beside the moxi checkout: 808M, 38641 files. It was cloned before the session began, so I can't tell how long the clone took. Files I read, all in notes/designs/any-clear-yes: cloud-prompt-acy-b1-f1-fix.md, cloud-brief-acy-b1-f1-fix.md, design.md, lead-notes.md, verify-b1-acy-b1-vb1.md and b1-build.md. I compared versions/design-v2.md with design.md and they are the same. No file the brief or the design sent me to was missing. What isn't here are the comms messages and logs the brief cites and the lead's helper scripts (vm-suite.sh, vm-static.sh, mini2-turn.sh). I went on from the brief's text, as the prompt says.
- **What this session could not do** that a builder on the lead's computer does:
  - The rounds commands (claim, next, check, merge-target, finish, switch): there is no round store here. No switch is needed.
  - The test machines: mini-1, mac1-vm, mini-2 (Windows) and mac-1 (macOS). Their runs are owed (Hand-in).
  - The commit step: `moxi repo rules` and its Commit-Check trailer. I committed in the repo's style, with no trailers and `[skip ci]` as the last line.
  - Skills: module-shaping (the public-surface mark). I went by CONTRIBUTING.md (see Decisions).
  - Firefox and WebKit browser runs, a render set, and a look at a render test's picture.
- **What I had to install or work around**:
  - /etc/uv/uv.toml (native-tls), the user checker, uv and the CA bundle copied, `git safe.directory`, tini from apt: about 1 minute, in the background while I read.
  - Playwright's Chromium 1248 linked to the preinstalled 1243: under a minute.
  - `moxi-dev check --static` compares with `main`, and GitHub's main is old, so a local `main` was pointed at the base da7565c. It was never pushed; under a minute.
  - The 10-minute foreground limit: the whole suite, the static check and the browser parts ran detached, with logs under /home/checker. One start of the suite was stopped by its own process group and run again after I stashed the tree under it (about 3 minutes lost).
- **Times (UTC, 2026-12-31)**: first command 04:00:23. Notes push 04:22, code push 04:26, last push: the commit of this report, about 05:10. Test and check runs took about 57 minutes of the wall time: the test file 2 runs of about 25 s each, the whole suite 15 min (plus 2.5 min for the stopped start), the static check and lint 4 min, and the browser parts 34 min.
- **Tokens** (this session's transcript, /root/.claude/projects/-home-user/ce7ee5ad-ab08-5ea5-a209-94c5d6bdffbb.jsonl, summed once per message id, taken 05:08 UTC): input_tokens 123, cache_read_input_tokens 7,918,944, cache_creation_input_tokens 127,756, output_tokens 40,582, requests 65.

## Hand-in

state: done
left: none
owed: Windows run of launcher's changed test file on mini-2: uv run --locked python -m pytest packages/launcher/tests/test_allow_list.py -n 2
owed: macOS run of the same on mac-1: uv run --locked python -m pytest packages/launcher/tests/test_allow_list.py -n 2
owed: launcher's plain suite and moxi-dev check --static on mac1-vm, by the lead's lines: vm-suite.sh launcher, then vm-static.sh (both passed here; see Runs)
owed: launcher browser tests in Firefox and WebKit: uv run --locked python -m pytest packages/launcher/tests -m browser -n 2 --ui-browser firefox, then the same with --ui-browser webkit
owed: the render step at the tip and a look at the pictures it writes. Not run here; this change touches no page files
owed: moxi rounds check moxi/any-clear-yes B1 --wait, by the lead or the queue; then finish, which the lead queues
owed: the static check's tags step fails only on CLOUD-REPORT.md, which names finding ids. On the lead's computer the section goes into b1-build.md, not into the repo, and this file is not landed

The fix pass is committed in cf4476182 on claude/cloud-build-acy-b1-f1. Nothing is uncommitted. L1 and L4 are fixed by design v2, section 1; L2 and L3 are settled by the same rule. Q1 and Q2 are for fleet-lead. The idle close of a request's thread stays on the small-fix list, as the lead note says.
