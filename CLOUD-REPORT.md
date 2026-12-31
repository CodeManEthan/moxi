# b2-build: session-window-at (stage B2 of memory-page), built in a cloud session

Branch `claude/cloud-build-mpg-b2`, from base 4db7792e7dbda5ace32c9393eccf83f7b7f78dd2. Every slice touches the sessions package and nothing else. No slice was on the branch before this session.

All runs below were on the cloud sandbox: Linux, 4 cores, Python 3.12, Chromium 1243 (linked under the revision Playwright 1248 asks for), pytest at `-n 2`, one run at a time.

Baseline at the base commit: `uv run --locked python -m pytest packages/sessions -n 2`: 3353 passed, 13 skipped, no failure.

## S1: the reader and the route's `at` (da41e5940)

Built:
- `view.records_around(source, at, kind, earlier, later)` and its `Moment` (records, `here`, `has_earlier`, `has_later`, `header_of`), with `AROUND_MAX` (480), `AROUND_DEFAULT` (30) and `MOMENT_KINDS`. It reads forward and counts records. The nearest record is the one whose time is closest to `at`; of several equally close, the first of the asked kind (`user`/`assistant`: a message of that role that isn't thinking; `tool`: a tool call; `result`: a tool result), else the first. Records before the nearest so far are kept in a 480-deep deque, so the read costs O(1) a record however the nearest moves. The read stops at 481 records past the nearest so far, whatever was asked, so `here` is the same record for every `earlier` and `later`. No record with a time gives None.
- `/api/window` takes `at` (epoch seconds, the same parse as the list's times), `kind`, `earlier` and `later` (each at most 480 by the route's own check; 481 is a 400). The answer then carries `here` and `has_later` and leaves out `turns`, `before` and `ended`. `at` with `turns` or `before` is a 422, and so are `kind`, `earlier` and `later` without `at`, and a negative side. A session with no record time answers as without `at`. Without `at`, every answer is as before.
- page.py's `WINDOW` and `WINDOW_QUERY` declare the new keys; the route's docstrings say them.

Tests (packages/sessions/tests/test_page.py, new): `test_at_reads_the_records_around_the_moment_counted_as_records[claude|codex|opencode]`, `test_a_turn_longer_than_the_window_is_cut_to_the_records_asked_for`, `test_short_turns_give_records_across_several_turns`, `test_of_several_records_of_one_time_the_first_of_the_kind_is_here[user|assistant|tool|result]`, `test_both_ends_of_a_session`, `test_earlier_and_later_stop_at_480_each`, `test_here_is_the_same_record_on_every_page`, `test_a_session_with_no_times_answers_as_without_at`, `test_without_at_the_window_answers_as_before`, `test_at_with_turns_or_before_and_its_keys_without_at_are_refused[7 cases]`; `test_the_page_declares_its_reads_and_one_gateway_read` updated for the query keys.

Runs: test_page.py 124 passed; sessions whole (no browser) 3374 passed, 13 skipped. `moxi-dev check --only` names, refs, pronouns, machine, times on packages/sessions: clean. ruff on the touched files: clean.

For the next slice: a forward read and a backward one word some records differently (a backward read has no line number; a Codex request's turn can differ), so tests match records by where they were read, not whole.

## S2: `with_state` and the event (8bc612d67)

Built:
- pagehandlers.py sorts its refusals into three kinds, each still an `lb.Refused` (so every other route and every answer without `with_state` is unchanged): `_Missing` (the live and archive lookups found no session, or the listing has no such subagent; `_SessionMissing` is one of them), `_Offline` (an archive folder that keeps the session or may keep it isn't answering, the lookup is slow, the archive pool is slow) and `_CantRead` (an `Unreadable` read, a config that can't be read, a listing that can't be listed).
- `/api/window?with_state=1` (`WITH_STATE_ASKED`) answers 200 with `state`: `shown` with the whole answer as without it, or `missing` with `This session's transcript isn't in any folder Sessions reads.` (`MISSING_LINE`), `offline` and `unreadable` with sessions' own words, each with only the session as asked and no records. Without `with_state`, each is the 422 it was.
- web: `feed.ts` reads a state answer (`WindowState`, `WINDOW_STATES`); `views.ts` gains `Ask` with `withState`, `windowPath(target, before, ask)`, `windowView`'s `missing`, `offline` and `unreadable`, and `stateSaid`, what the block tells its page; `view.ts`'s `openSession(target, ask)` keeps the ask for every read of the window; `window.ts` asks with it and sends `moxi-window-state` with `{state, line}` (bubbling, composed) after each read that changes the state.

Tests: test_page.py `test_with_state_a_shown_window_is_the_same_answer_with_its_state`, `test_with_state_a_session_nowhere_sessions_reads_is_missing`, `test_with_state_a_subagent_the_listing_lacks_is_missing`, `test_with_state_a_compressed_rollout_is_unreadable_with_why`, `test_with_state_a_wrong_ask_is_still_refused`, `test_with_state_an_offline_archive_is_offline_with_the_refusals_words[False|True]`, `test_with_state_an_archived_session_is_shown_and_one_nowhere_is_missing`. feed.test.mjs `a window answer with its state is read; one that can't be shown has no records`. views.test.mjs `the window's query asks for its state only when asked`, `a window that can't be shown is drawn in its state with sessions' line`, `the state the block tells its page`. test_browser_components.py: the contract test's window routes now carry `with_state=1`; `test_a_session_the_page_server_cannot_find_shows_why` now sees `missing` with its line and the event; new `test_the_block_tells_its_page_once_per_state` (a refresh that leaves the state tells nothing).

Runs: test_page.py 132 passed; sessions whole (no browser) 3382 passed, 13 skipped; node tests (packages/sessions/web, `npm test`) 429 passed; test_browser_components.py `-m browser` 20 passed (Chromium); `npm run check` (types and built files): match. Checks as in S1: clean.

For the next slice: `parseWindow` now returns its own object, and a state answer is read with an empty header and no records.

## S3: the block's `at` and `kind`, the mark, the scroll, Show earlier and Show later (4908916e2)

Built:
- module.py declares the block's `at` (string, epoch seconds) and `kind` (enum `user`, `assistant`, `tool`, `result`), and says the event in the block's doc.
- `views.ts`: `Ask` gains `at`, `kind`, `earlier`, `later`; `windowPath` sends them only with `at`; `MOMENT_KINDS`, `MOMENT_DEFAULT` (30), `MOMENT_STEP` (60), `MOMENT_MAX` (480), `HERE_LINE` (`The moment you opened`), `REST_LINE` (`Open in Sessions for the rest`), `momentSides`, `askMore`; `pages()` gives `here`. `feed.ts` checks `here` and `has_later` and fills a moment answer's missing `turns`, `before` and `ended`.
- `view.ts`: `renderItem(item, label, here)` puts `data-here="true"` and a screen-reader-only `The moment you opened` on the record of the moment; `momentLine` (the component's line past each side) and `askAgain` (read the window again with a new ask, keeping what is drawn until the answer comes).
- `window.ts`: reads `at` and `kind` (an `at` that isn't a number 0 or more is the block's own refusal line); the mark's style (a 1 px accent border with the 3 px accent left edge and the `--moxi-accent-soft` tint, theme tokens, so light and dark follow the theme); one `scrollIntoView({block: "center"})` per opened moment, never again on a page or a refresh; `Show earlier` and `Show later` each ask 60 more on their side (30, 90, ... 450, 480), and a side at 480 with more to come links `Open in Sessions for the rest`. A subagent opened inside the block opens without the moment, and Back returns to the moment as it was asked.

Tests: views.test.mjs `a moment's query names at, its kind and each side only when given`, `each side of a moment offers more up to 480, then the rest in Sessions`, `the record of the moment is the answer's here, and none for other reads`; feed.test.mjs `a window read around a moment is read with its here, and without turns, before or ended`; test_browser_components.py `test_a_moment_is_marked_and_scrolled_to_once` (the mark's border and tint read from the computed style, the screen reader's words, in the viewport, one scroll, none on Refresh), `test_a_moment_pages_both_ways_and_keeps_its_mark`, `test_a_side_at_480_with_more_to_come_opens_sessions_for_the_rest`, `test_a_moment_at_the_sessions_start_says_so`, `test_a_block_without_a_moment_marks_nothing`, `test_a_moment_the_block_cannot_read_is_refused`; test_page.py's announcement test pins the new attributes.

Runs: test_browser_components.py `-m browser` 32 passed (Chromium); node tests 433 passed; sessions whole (no browser) 3382 passed, 13 skipped; `npm run check`: match. Checks: clean.

For the next slice: an enum attribute's bad value is refused by the shell's `place()` before the block sees it.

## S4: the subagent's place, `archived`, the link, README and changelog (d7499f008)

Built:
- `views.ts`: `subagentTarget(harness, session, agent)` beside `UNDER_PARENT`: under the parent's session for Claude Code, Muse Code and Copilot CLI, else the `agent` id opened as the session. The route goes on refusing `agent` for those harnesses (unchanged). The block no longer refuses such an `agent`; it maps it.
- `archived`: the block's new bool attribute; `Ask.archived`; `windowPath(target, before, ask)` and `subagentsPath(target, ask)` send `archived=1`; `SessionView.openSession(target, ask)` takes it with the rest of the ask, as a parameter a caller gives, so the Sessions page can pass it later. `openRoute(target, answer)` is the route `Open in Sessions` (and `Open in Sessions for the rest`) opens: the session or subagent shown, with `?archived=1` when the answer carries `archive_root`. `feed.ts` declares `archive_root`.
- module.py declares `archived` and words `agent` for every harness. README (the block's attributes, the moment, the states, the route's keys) and CHANGELOG (three lines under Unreleased).
- Not touched, as the note says: thread-page.ts, pane.ts, transcript.ts, address.ts. The Sessions page still refuses an archived session's address.

Tests: views.test.mjs `a subagent opens where its harness keeps it, for every harness`, `archived goes with each read of the window and the subagents when asked`, `Open in Sessions names the session or subagent shown, and the archive it came from`; test_browser_components.py: the contract test with `archived` (both routes carry `archived=1`), `test_the_agent_attribute_opens_a_codex_subagent_as_its_own_session`, `test_an_archived_block_reads_a_live_session_as_its_own`; test_page.py's announcement test pins `archived`.

Runs (all at the tip d7499f008, on the sandbox):
- sessions whole, no browser: 3382 passed, 13 skipped (87 s).
- sessions browser suite, Chromium, `-m browser -n 2`, in three parts by file: 145 passed (381 s); 186 passed, 24 skipped (451 s; each skip is an install-shape skip: a test written for a full or a small install, launcher, comms or usage present or not, Chromium-only clipboard); 170 passed (441 s). 501 passed, 24 skipped in all.
- node tests (packages/sessions/web, `npm test`): 436 passed.
- `npm run check`: types and built files match.
- test_browser_components.py `-m browser -n 2` five times over (its tests wait on events and responses): 40 passed each time (59 s each).
- `moxi-dev check --only` names, refs, pronouns, machine, times on packages/sessions: clean. ruff: clean. `moxi-dev check --only lint packages/sessions`: contracts kept, deptry clean, exit 0. `moxi-dev check --static`: every step passes, exit 0.

## Decisions the design left open

1. With `with_state=1`, a wrong ask (`at` with `turns`, `kind` without `at`, a bad `before`, an `agent` for a harness whose subagents are sessions of their own, a bad id) stays a 422, not a state: those are the caller's mistakes, not a transcript that can't be shown. A `ValueError` from the read (a `before` that is not one of the source's positions) stays a plain 422 too. Weight: minor. Forecloses nothing; a later build can map them to `unreadable` in `window_route`.
2. The event for a read that gave no state answer: a 422 is told as `unreadable` with its text, a failed read with no window read before it as `unreadable` with the failure's line, a failed read after a good one keeps the kept state, and sessions gone tells nothing. Weight: minor. Forecloses nothing.
3. `moxi-window-state` is not declared in the announcement: a component's declaration has no key for events (ui's attribute types are string, int, bool and enum only). It is in the block's `doc`, its source comment and the README. Weight: minor. If ui adds events to the contract, it belongs there.
4. The block refuses, with its own line, an `at` that is not a number 0 or more, rather than reading the last turns. A bad `kind` never reaches the block: the shell's `place()` refuses an enum's other value. Weight: minor.
5. `Show earlier` and `Show later` start at the route's 30 and step 60 to 90, 150, ... 450, then 480. Weight: minor.
6. The mark: a 1 px accent border, the 3 px accent left edge the message rows have, and the `--moxi-accent-soft` tint; theme tokens only, so light and dark follow the theme. The screen reader's words are a visually hidden span inside the record. Weight: minor; not looked at by eye here (see owed).
7. A subagent opened from the listing inside a block placed at a moment opens at its last turns; Back returns to the moment as it was last asked (with its pages), and doesn't scroll again. Weight: minor.
8. `line` is declared with the `scrub` mark, since it can name a folder; the route is not a gateway route, so nothing acts on it today. Weight: minor.
9. No render test was added: the sessions page already has render-marked tests with data (test_browser_list.py and others), and the window block is not a page. Weight: minor.

None forecloses B3 or B6: B6 can call `openSession(target, { archived: true })` and `subagentsPath(target, { archived: true })` directly.

No setting was added, and no deploy step is needed: no switch to record.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the checkout at `/home/user/moxi`; 835 MB (`du -sh`, its `.git` included), 39,675 files outside `.git`. It was cloned before this session's first command, so its clone time can't be told from here. Files of it read: `notes/designs/memory-page/cloud-prompt-b2.md`, `brief-b2-build-1.md`, `base-b2-1.md`, `note-b2.md`, `lead-notes.md`, `slices-b2.txt`, and `design.md` (sections 1, 2, 4, 10, 11 and 12; not 3 and 5 to 9, which are other stages'). Not read: `design-records.md`, `recheck-v2.md` (the note quotes the one line of it this build needs), the other stages' briefs.
- Named but not in the copy: the prototype folder `~/notes/home/moxi/memory/prototypes/a-search/` (named in design.md's first paragraph; not needed for B2, went on without it); `b2-build.md` in the round folder (the report the brief names; there were no earlier sections of it, and no commits past the base, so the build started from S1); the module-shaping and commit skills (named in the commission's checklist and in the repo's lines; not in the copy, went on without them, see below).
- Not done here that a builder on the lead's computer does, each owed or replaced:
  - the rounds commands (`moxi rounds claim`, `next`, `check`, `merge-target`, `finish`, `switch`): none run; no switch was needed.
  - the test machines: no Windows run on mini-2 and no macOS run on mac-1 (owed below); no moxi remote run.
  - the commit step: no `moxi repo rules`, so no Commit-Check trailer; commits carry the repo's subject-and-body style and end in `[skip ci]`, under this place's own identity.
  - skills: no module-shaping skill: I read CONTRIBUTING.md (naming, units, one word per concept, sorted lists) and kept the new public names to the design's list (the block's `at`, `kind`, `archived`, the event; the route's `at`, `kind`, `earlier`, `later`, `with_state`), with the helpers inside sessions; `view.records_around` and its constants are sessions' own, not in `moxi_sessions.api`, so no interface number changed. No commit skill: the commit step above.
  - Firefox and WebKit runs and the picture set (render): not tried here (owed below).
- Installed or worked around, with the time each cost:
  - `native-tls = true` in `/etc/uv/uv.toml`, the user `checker`, uv and the CA bundle copied, the checkout given to checker, safe.directory: about 1 minute.
  - tini from apt, in the background while reading: about 1 minute.
  - `npm ci` at the root, as checker, with `NODE_EXTRA_CA_CERTS` set to the bundle: about 1 minute, in the background.
  - Playwright 1248 asks for `chromium-1248`; the preinstalled one is 1243: linked `/home/checker/.cache/ms-playwright/chromium-1248` and `chromium_headless_shell-1248` to `/opt/pw-browsers/*-1243` and made `/opt/pw-browsers` readable: 2 minutes. Every Chromium run passed on it.
  - Runs past the tool's two-minute foreground bound went to the background with logs under `/home/checker`, and were waited on to their end. Nothing of mine still runs.
  - `uv run` rebuilt the workspace's packages on most runs after the checkout changed owner; a few seconds each.
  - The base commit was not in the fetched `ci/main` ref; fetching it by its hash brought it (no unshallow needed).
- Times (UTC, 2026-12-31): first command 13:27:44; last push: the push of this report's commit, just after 14:48. Of the about 80 minutes, about 40 were test and check runs (the baseline 1.5 min; S1 to S3 about 8 min; the tip's whole suite and browser suite 23 min; the five repeats 5 min; `--static` 5 min; the rest node tests, builds and the scoped checks).
- Token count, taken at 14:47:32 UTC from this session's transcript (`/root/.claude/projects/-home-user/<session>.jsonl`, the newest), every assistant record summed once per message id: input_tokens 266; cache_read_input_tokens 25,880,812; cache_creation_input_tokens 246,369; output_tokens 94,486; requests 142.

## Hand-in

state: done
left: none
owed:
- Windows (mini-2), from the repository's root: `uv run --locked python -m pytest packages/sessions -n 2`, and in `packages/sessions/web`: `npm test`
- macOS (mac-1), from the repository's root: `uv run --locked python -m pytest packages/sessions -n 2`, and in `packages/sessions/web`: `npm test`
- Firefox: `uv run --locked python -m pytest packages/sessions/tests/test_browser_components.py -m browser --ui-browser firefox -n 2`, and the rest of sessions' browser suite the same way
- WebKit: `uv run --locked python -m pytest packages/sessions/tests/test_browser_components.py -m browser --ui-browser webkit -n 2`, and the rest of sessions' browser suite the same way
- the picture set at the tip: `moxi rounds render moxi/memory-page B2`, and a look by eye at the mark in light and dark
- the round's check at the tip: `moxi rounds check moxi/memory-page B2 --wait`, from the lead or the queue

The four slices are built and pushed on `claude/cloud-build-mpg-b2`, in their order: S1 da41e5940, S2 8bc612d67, S3 4908916e2, S4 d7499f008, each with its tests green on the sandbox in Chromium. Nothing is in the tree uncommitted. The brief's block says the builder finishes; per the repo's lines this is handed in instead, and the lead queues the finish after the check.
