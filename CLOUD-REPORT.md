# b1-build: any-clear-yes, stage B1 (cloud session)

Branch `claude/cloud-build-acy-b1`, from the base da7565c944532844c8d28bc18b16f7f2a4a31796. The ref `ci/queue-da7565c94453-1173` is gone from origin; the commit was fetched by its id.

## Slice 1: the rule of section 1, its sentences and the README, and the two faults of section 2

Commit: a2968b627 (`launcher: any clear yes counts at a held launch, and an uncounted reply is told`).

### What changed

Only packages/launcher: `src/moxi_launcher/allow.py`, `tests/test_allow_list.py`, `README.md`, `CHANGELOG.md`.

**The rule (allow.py).**
- New lists: `HARMLESS` (the 12 phrases), `OPENERS` (the 10 opening words), `MORE_YES` (the 21 new yes words and phrases), `CONDITIONS` (the 8 condition words). Each is in `__all__`, in sorted order. `YES_WORDS`, `NO_WORDS`, `NEGATIONS` and `HOLD_WORDS` are unchanged.
- `_cleared(text)` folds case and the apostrophe's marks, then takes out the harmless phrases as whole words, longest first (one regex, built from `HARMLESS`).
- `_opened(text)` returns the reply's words from its first real word on, and what yes they open with: `_PLAIN` (one of the eight words), `_MORE` (one of `MORE_YES`, matched only whole and longest first) or None. It passes over opening words but checks for a yes phrase at each place first, so "please do" is a yes and "please, yes" is "yes". Words are split on whitespace and only their edges are stripped, as `first_word` did before, so "yes-ish" and "yes,no" are still no yes.
- `first_word` is now the first word after steps 1 and 2. `says_wait` reads what is left once the harmless phrases are out. `says_both` is any yes opening plus a hold word. `verdict` follows section 1's order: a yes opening, then the hold words, then the question mark or condition for `_MORE` openings only, then the no words. `quoted_verdict` reads as `verdict` does, and also reads as a no any words that hold a negation and don't open with one of the eight words.
- `_unclear(words)`: true for a harmless phrase or an opening word with nothing else, or for a `_MORE` yes that asks or sets a condition. `_relayed` uses it, so a chat's `yes: "sure, if the tests pass"` or `yes: "no problem"` is asked again (see decision D2).
- The sentences: `NOT_READ` and `NOT_PLAIN` are reworded, and a new `CLEAR_YES` is the answer line that `reply_line` and `unattended_question` both use. `SaidNotYes` now says "the words quoted are no clear yes", and its hint names "yes, no problem" and the condition rule. Its says-both branch keeps its words. All of these name "yes, no problem" as a yes that counts.

**Every caller of the reading functions** (searched across all packages; only launcher calls them):
- `verdict`: `_relayed` (a chat's head), `_read_reply` (a door's reply, and an operator-tier reply), `check_typed` (the whole-message check of a yes typed in the session).
- `quoted_verdict`: `_relayed` (each quoted part, or comms' words line) and `quote` (the `--said` check).
- `says_both`: `_decide` (NOT_PLAIN vs NOT_READ) and `SaidNotYes`.
- `says_wait`: `verdict`, `says_both` and `_relayed`.
- `first_word`: only `_opened`'s users now. It is public in `__all__`, and nothing outside allow.py calls it.
- The services package has its own `NEGATIONS` in `moxi_services/approvals.py`, which is a separate code-word check. It is not a reader of these replies and is left as it is.

**Fault 1: an uncounted reply tells nobody why.** The silent case was `moxi launcher allow --request ID`. `make_request` dropped `answer_of`'s lines and raised `ChangeHeld(row)`. `ChangeHeld` now takes the lines and puts each in its problem, so the asker sees which reply didn't count and why. The queue's read (`_tell_once` with `queue_conn`) used to tell only the reply's author. It now also keeps a tell for the agent that asked (`asker_of(row)`, when that is someone other than the replier), with key `("allow", ID, "unread-asker", MSG)` and the text `asker_words(row, reply, why)`. `tell_at_tick` sends it as it sends every allow notice. On a command's own read the asker is the one running it, and the lines are printed there (as before for `run --declaration` and approvals).

**Fault 2: the thread closes on an uncounted reply.** The command's tell (`_session_tell`) replied in the request's open thread with posture `none`, and comms closes an open thread on a `none` reply. The tell is now sent with no posture of its own (`posture=None`), so it takes the thread's posture and leaves it open. A second `--request` read sends nothing more (the tell is sent once per reply) and closes nothing. Each tell is a member of the thread, so `ask` now sends the request with `no_cap=True`: comms' reply cap of 8 can't close it early. **What needs comms:** comms also closes an open thread after an hour with no message, and `allow.wait_hours` can be up to 24. `api.send` (a session's send) takes no `replies_until` and has no exemption from the idle close; only the send-only names (`send_as`, `send_under`, `tell`) do. Keeping a session's request thread open past an idle hour needs comms to take `replies_until` on `send` for a session sender, or to exempt such a thread from the idle close. That part is not built. `_notice_as` sends a notice answered at a terminal (posture `none`), which takes no reply anyway, so it is unchanged.

### Tests

New tests in `tests/test_allow_list.py`:
- `READINGS`, the table: 86 rows, each a reply with its reading by a door and as quoted words. It holds every example of section 1, every harmless phrase, opening word and new yes word, the lead's extra rows, the empty reply, and replies made only of harmless phrases and opening words. It runs through four roads:
  - `test_a_door_s_reply_reads_as_the_table_says`: a door's reply through `answer_of`, plus the NOT_READ or NOT_PLAIN line for those asked again.
  - `test_a_chat_s_quoted_words_read_as_the_table_says`: comms' words line, and `yes: "<words>"` in quotes.
  - `test_a_said_quote_reads_as_the_table_says`: `run --declaration ID --said WORDS`, which records the yes or refuses with said-no, said-not-yes or said-empty.
  - `test_a_yes_typed_in_the_session_reads_as_the_table_says`: `check_typed`, the whole-message check.
- `test_the_words_that_say_how_to_answer_name_a_clear_yes`.
- Fault 1: `test_allow_request_says_why_a_reply_did_not_count` and `test_the_tick_tells_the_asker_too_why_a_reply_did_not_count`.
- Fault 2: `test_the_request_opens_its_thread_with_no_cap` and `test_a_second_request_read_leaves_the_thread_open_for_the_answer`.
- The four fault tests, and the updated `test_a_reply_that_is_neither_is_told_once_by_two_readers`, were run against allow.py with only the fault fixes reverted (the rule kept): all 5 failed. With the fixes, they pass.

Existing tests changed:
- `MORE_BOTH` loses "yes, no problem", which now counts. It is the only one of the tests' yes-and-no replies that changes sides; the table has it as a yes.
- `test_a_yes_that_also_says_no_is_told_once_and_a_plain_answer_then_counts` now uses "yes, but wait".
- `test_a_reply_that_is_neither_is_told_once_by_two_readers` now expects posture None (fault 2).
- `test_empty_words_and_a_no_are_refused_with_nothing_recorded`: "launch it" was said-not-yes. Section 3 makes it a yes, so the row is now "go".
- `test_the_request_tells_a_chat_that_only_the_user_answers` now checks for `CLEAR_YES`.
- `FakeComms.send` keeps its other keyword arguments (`options`).

### Runs (all on this cloud sandbox, Linux, 4 cores, as the user checker, -n 2)

- Baseline at da7565c, launcher's allow-list, approvals and asking tests (test_allow_list, test_approvals, test_ask_no_agent, test_doctor_asking, test_live_timer_asks, test_relaunch_asked, test_saved_asking): 692 passed, 1 skipped, 28 s.
- The same files at the slice: 1034 passed, 1 skipped, 34 s.
- The whole launcher suite (`packages/launcher/tests`, default markers): 15469 passed, 14 skipped, 864 s.
- `moxi-dev check --only names|ruff|refs|pronouns|machine|times packages/launcher`: all clean. `--only lint packages/launcher`: pass (sync, lint, deptry). `--static`: exit 0, every step pass. A local `main` was set to the base commit for it, and never pushed.
- Launcher browser tests in Chromium (`-m browser`, the 38 test_browser_*.py files in two parts): part A, the first 19 files: 356 passed in 1138 s. Part B, the last 19: 251 passed in 849 s. The Playwright here wants Chromium revision 1248, but the sandbox has 1243 preinstalled. It is linked under that name in /home/checker/.cache/ms-playwright and ran without a fault.

### What the next slice must know

There is no next slice. Section 2's idle close is left for comms (above).

## Decisions the design left open

- **D1: quoted words keep today's no (weight: small, forecloses nothing).** `quoted_verdict` reads as a no any words that hold a negation and don't open with one of the eight words. This includes words opened by a new yes word: "absolutely not", "go ahead, not yet", "I agree but not now". These were a no as quoted words before (the new words were no yes then). Keeping them a no keeps "every reply that counted before still counts". For a door's reply they are asked again, as section 4 says. Neither reading launches anything.
- **D2: a chat's yes with the person's words asked again (weight: small).** Before, a chat's `yes: "<words>"` counted unless the words said the opposite or anything said no or wait. Now it is also asked again when the quoted words are, by section 1, only a harmless phrase or opening words, or a new-word yes that asks or sets a condition. This makes the chat's quoted words read as section 1 says. It also stops `yes: "um"`, which counted before (no test had it).
- **D3: words the lists don't know, after a chat's yes, still count, as before.** `yes: "go"` and `yes: "maybe yes"` are examples (the table's UNKNOWN rows). Changing this would add a restriction the design didn't ask for. It is a question below.
- **D4: no apostrophe, no harmless phrase.** "dont wait" written without the apostrophe is not taken out as a harmless phrase. Its "dont" stays a hold word, so it is asked again. The design folds the apostrophe's marks; it doesn't say to read a missing one.
- **D5: the asker's tell on the queue's read** is new, and comes once per reply (or once per request for a chat), with key `unread-asker`. It adds a notice. It adds no setting and no switch.
- **D6: posture None and no_cap on the request** (fault 2). Both are ordinary arguments of comms' `send` at the interface already read.

## Questions to fleet-lead (on the design)

- **Q1: "launch it tomorrow" / "sure, in an hour" / "go ahead tonight" count now.** None of them holds a hold word or a condition word, so each reads as a yes and launches now, though the person may have meant later. "later" is a hold word, and "do it tomorrow, not today" is caught by "not". Should time words ("tomorrow", "tonight", "in an hour") be added to the hold or condition words? Not built; the rule is as the design gives it.
- **Q2: a chat's yes with quoted words the lists don't know** (`yes: "maybe yes"`, `yes: "go"`) counts, as it did before. With section 1, the same words at a door are asked again. Should quoted words have to read as a yes by themselves? Not built (D3).
- **Q3: the idle close of a session's request thread** (an hour with no message) needs comms. See fault 2.

## The cloud session

- **The notes copy**: /home/user/moxi-notes, beside the moxi checkout, 804M, 38358 files. It was cloned before the session began, so I can't tell how long that took. Files I read, all in notes/designs/any-clear-yes: cloud-prompt-b1.md, brief-b1-build-1.md, base-b1-1.md, note-b1.md, design.md, slices-b1.txt, lead-notes.md, round-note.md, and versions/design-v1.md (compared with design.md: the same). I did not read queue-acy-b1-vb1.md, which is the checker's brief. No file the brief or design sent me to was missing. The brief's commission names the module-shaping skill (marked public-surface), which is not here (below).
- **What this session could not do** that a builder on the lead's computer does:
  - The rounds commands (claim, next, check, merge-target, finish, switch): there is no round store here. No switch was added; the build adds no setting.
  - The test machines: mini-2 (Windows) and mac-1 (macOS) runs are owed (Hand-in).
  - The commit step: `moxi repo rules` and its Commit-Check trailer. I committed in the repo's style with `[skip ci]` as the last line and no trailers.
  - Skills: module-shaping (the public-surface mark). I went by CONTRIBUTING.md instead. The new public names are module constants (`HARMLESS`, `OPENERS`, `MORE_YES`, `CONDITIONS`, `CLEAR_YES`) and one function (`asker_words`), each in allow's `__all__` in sorted order. The helpers are private (`_cleared`, `_opened`, `_asks`, `_unclear`, `_PLAIN`, `_MORE`). No verb, flag, config key or `--json` field is added.
  - Firefox and WebKit browser runs, a render set, and a look at a render test's picture.
- **What I had to install or work around:**
  - The queue ref was gone; I fetched the commit by its id (under a minute).
  - Wrote /etc/uv/uv.toml (native-tls), made the user checker, copied uv and the CA bundle, ran `git safe.directory`, and installed tini with apt (about 2 minutes, mostly apt in the background).
  - Linked Playwright's Chromium 1248 to the preinstalled 1243 (under a minute).
  - `moxi-dev check --static` refuses `--base` and compares with `main`. GitHub's main is old, so I pointed a local `main` at the base commit (never pushed; about 2 minutes lost to two refused calls).
  - The 10-minute foreground limit: the long runs went to the background with logs under /home/checker.
- **Times (UTC, 2026-12-31)**: first command 02:14:50, notes push 02:16, code push 02:46, last push: the commit of this report, about 03:31. Test and check runs took about 75 minutes of the wall time: the baseline and slice runs 1 min, the whole suite 14.5 min, the checks about 6 min, browser part A 19 min, browser part B 14 min, plus probes.
- **Tokens** (this session's transcript, /root/.claude/projects/-home-user/2343fec5-d4e2-5294-8de1-f5191914343c.jsonl, summed once per message id, taken 03:29 UTC): input_tokens 195, cache_read_input_tokens 17,467,975, cache_creation_input_tokens 200,228, output_tokens 64,322, requests 103.

## Hand-in

state: done
left: none
owed: Windows run of launcher's changed test file on mini-2: uv run --locked python -m pytest packages/launcher/tests/test_allow_list.py -n 2 (changed test file: packages/launcher/tests/test_allow_list.py)
owed: macOS run of the same on mac-1: uv run --locked python -m pytest packages/launcher/tests/test_allow_list.py -n 2
owed: launcher browser tests in Firefox and WebKit: uv run --locked python -m pytest packages/launcher/tests -m browser -n 2 --ui-browser firefox, then the same with --ui-browser webkit
owed: the render step at the tip (the build's finish waits on it) and a look at the pictures it writes. Not run here; this change touches no page files (web/, page.py, pagehandlers.py)
owed: moxi rounds check moxi/any-clear-yes B1 --wait, by the lead or the queue

The one slice of B1 is built in commit a2968b627 on claude/cloud-build-acy-b1, from base da7565c. Nothing is uncommitted. The idle close of a session's request thread needs comms and is not built (fault 2, Q3). Q1 to Q3 are questions to fleet-lead. No deploy step is needed.
