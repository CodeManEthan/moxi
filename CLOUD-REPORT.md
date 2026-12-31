# Browser tests that word a date by their own clock: build of B1

No code commit. None of the 17 named tests is real, so S1 commits nothing. S2 found one real red that is outside them. It can't be fixed in the tests alone within the scope's limits, so it is written down here and left for the lead.

**Red on main now, and the page's layout is at fault:** `packages/sessions/tests/test_browser_list.py::test_each_row_keeps_its_facts_on_one_line_from_1280_px_up[12-hour]`. It is red from midnight in the test zone, Asia/Kolkata (Dec 31, 18:30 UTC), until the 7th and 8th days back fall in the shown year again (Jan 9 in that zone). At 18:35 UTC today it failed at the real time with no clock moved. Before 18:30 UTC it was green at the real time. The sessions seeded 7 and 8 days back (session ids …29 and …2a, `claude(root, 40 + k, noon(days))` for 7 and 8) have no typed message. Their name cell then reads `proj-a · started 2026-12-25 11:50 AM`, not `proj-a · started Dec 25 11:50 AM`. That longer dated form wraps the 256 px session-name cell to two lines at 1280 px in the 12-hour clock: `c-session name: 256 px, words 244 px, 37 px high`. The 24-hour arrangement still fits. The test is right: the page fails to keep a row on one line in the first eight days of every January.

## S1: the 17 named tests

No commit: none of them is real.

How the clock was set: a scratch pytest plugin (`-p shiftclock`, PYTHONPATH in the scratch folder, never committed), in several forms:
- (a) It moves `time.time` and `time.time_ns` in the test process. It installs every new Playwright context's clock at the moved moment (`context.clock.install`; a test's own `set_fixed_time` still wins). It replaces `datetime` with a subclass whose `now()` reads the moved `time.time`, in the test modules that import `datetime` by name: this covers `days_since` in test_browser_list.py.
- (b) Form (a), and also `moxi.proc.spawn` adds libfaketime (`LD_PRELOAD`, `FAKETIME=+<offset>s`, `FAKETIME_DONT_FAKE_MONOTONIC=1`) to the children it starts. That is the test shell, and through its env, the page servers it starts.
- (c) The page clock alone (`SHIFT_PAGE_ONLY`), for a clock earlier than the real time. A test process moved back gets 403 from the shell's sign-in.

The test zone is Asia/Kolkata (`moxi_ui.testing.times.ZONE`).

### packages/sessions/tests/test_browser_list.py: the 14 reds (day groups, the when filter, rows)

Answer: the test clock's own.

Proof:
- Under (a) at Jan 2, 2027 12:00 UTC, 14 failed and 32 passed. These are the same 14 as the first builder's:
  - test_the_groups_are_active_recently_then_the_days_then_earlier[12-hour|24-hour]
  - test_a_row_is_one_line_of_six_cells_whether_or_not_it_has_a_typed_message[12-hour|24-hour]
  - test_a_row_opens_from_the_keyboard_by_its_chevron[12-hour|24-hour]
  - test_earlier_says_how_many_and_how_far_back_and_show_brings_its_days[12-hour|24-hour]
  - test_the_program_line_shows_and_hides_its_rows_and_is_absent_without_any[12-hour|24-hour]
  - test_the_harness_filter_lists_the_harnesses_with_sessions_and_narrows_the_list[12-hour|24-hour]
  - test_the_when_filter_takes_today_and_a_range_of_days[12-hour|24-hour]
- Every red shows the page's day groups on the real day. The test expected `['Active recently', 'Thu 2026-12-31', 'Wed 2026-12-30', …]`; the page showed `['Active recently', 'Today', 'Yesterday', 'Tue Dec 29', …]`. The when filter expected `2026-12-28 to 2026-12-29` and showed `Dec 28 to Dec 29`. Moving `datetime.now` as well changed nothing.
- Reading the code: the page's `today` comes from the page server's answer (`"today": lists.shown_day(now)`, with `now = time.time()` in moxi_sessions pagehandlers.py and lists.py). The page server is a child of the test shell, which `moxi_ui.testing.shell` starts with `proc.spawn`. A clock moved in the test process does not reach it. The test's expectations come from `DAYS`, which reads `time.time`, and from `date_words`, which writes the year whenever the day's year is not today's year. On a machine whose own clock reads that day, the page, the server and the test agree.
- Under (b) at Jan 2, 2027 the file gave 1 failed and 45 passed. All 14 are green. The one red is the real one above, in S2.

### packages/usage/tests/test_browser_overview.py::test_the_calendars_month_names_and_the_pace_charts_end_labels_stay_clear[390] and [1280], and packages/usage/tests/test_browser_windows.py::test_the_53_week_map_opens_sessions_over_the_day_picked

Answer: not real. The first builder's reds did not come back at any clock made here.

Proof:
- Under (a) at Jan 2, 2027 12:00 UTC, the three tests passed twice (once with `datetime.now` moved and once without). Both files whole passed 44 of 44, three runs.
- Under (c), the page clock alone, the three passed at Nov 2, 2026 12:00 UTC (the probe's first-days-of-a-month case) and at Jan 2, 2027.
- At the real time the three passed at 17:5x UTC. Both files whole passed 44 of 44 at 18:36 UTC, which is after midnight in Kolkata, so the real clock itself stood in 2027 in the test zone.
- The probe asked whether the calendar's month names collide in the first days of a month. They did not collide at Nov 2 or at Jan 2. The page shows no fault here.
- Under (b), with the usage page server under libfaketime, both files went red in 18 tests at Jan 2 and in 2 tests at Dec 31 18:31. These reds are faketime's own: `usage's page server is down: start failed (exit 1)`, 502 answers, and readings stamped on a different clock from the server's ("Read Thu 11:46 PM" against a Saturday page). None of them is a worded date against its other form, and the same files are green at the real time after 2027 began in Kolkata.

## S2: the suites the first sweep cut or ran one way only

No commit. One real red was found, the one at the top. It can't be fixed in tests alone within the limits.

The search, by reading, in the plain Python tests of sessions, slots, statusline, tunnel, turns, ui and usage, and in rounds' tests:
- Short dates, `\b(Jan|…|Dec) [0-9]{1,2}\b`, outside the browser files:
  - slots: test_screens.py (a quota card's own text, "Resets Dec 18, 10:47 PM.")
  - usage: test_connector.py, test_grok_screen.py, test_times.py, test_unscheduled_resets.py
  - rounds: test_build_count.py
  - sessions, statusline, tunnel, turns and ui: none
  
  Reading them: each gives its formatter a fixed `now`/`AT` (usage test_times, test_unscheduled_resets, test_connector's `NOW`), or reads its own screen text (slots, grok). test_grok_screen's `test_each_reset_form` checks month, day and hour, never the year.
- "This year", `.year ==`, `date.today()`, `%b %` hits: rounds test_page_answers.py (an option named "this year", not a date), usage test_bench.py (`date.today()` for read counts) and sessions test_browser_list.py (`date_words`, year-aware).
- Days counted back from today in the same file as code that words a date: only slots test_doctor.py, and its day count is for hook failures and words no date.
- The browser files: sessions test_browser_list.py was run whole under (b) at three clocks and at the real time. The red under (b) was the S2 red above.

Runs (one at a time, -n 2, Chromium):
- sessions test_browser_list.py, browser, under (b):
  - Jan 2, 2027 12:00 UTC: 1 failed, 45 passed
  - Jan 1, 2027 00:30 UTC: 1 failed, 45 passed
  - Dec 31, 2026 18:31 UTC: 1 failed, 45 passed
  - real time 18:34 UTC: 1 failed, 45 passed
  
  The red is the same test each time: test_each_row_keeps_its_facts_on_one_line_from_1280_px_up[12-hour].
- usage test_connector.py, test_grok_screen.py, test_times.py and test_unscheduled_resets.py under (a) at Jan 2, 2027: 2 failed, 282 passed. The 2 are test_the_real_pass_runs_in_a_child_and_the_test_never_takes_the_index_lock and test_a_child_ended_after_the_passs_final_write_leaves_a_current_valid_index (`assert 148797 <= 600`, a child's pass stamped on the real clock). Both pass at the real time. They are the test clock's own (a child's time).
- slots test_screens.py under (a) at Jan 2: 269 passed.
- rounds test_build_count.py under (a) at Jan 2: 66 passed.

Not run: rounds' other candidate files (the search named none), and the plain suites of sessions, slots, statusline, tunnel, turns and ui whole. The search named no file in them, and the lead's note limits runs to the files the search names.

## Decisions

- **The S2 red is left unfixed.** Weight: large, because it is red on main from 18:30 UTC today until Jan 9 in Kolkata and stops every landing. The page's day words come from its page server, which runs as a child of the test shell on the machine's own clock. No sessions test can hold that clock today: sessions' own tests set the page clock only, with `page.clock.set_fixed_time`/`install`, and that does not change the server's `today`. The scope rules out each of these fixes:
  - a src change, for a clock the test shell takes or a page that fits the dated form;
  - loosening the test;
  - moving its seed.
  
  The lead has three ways forward: (1) fix the sessions page so a dated start keeps the name cell on one line at 1280 px; (2) give the test kit a fixed clock for its page servers, a src change under packages/ui/src/moxi_ui/testing; (3) choose for this test a seed whose 7th and 8th days don't cross the year. Option (3) works only for this test, because the module's seed is shared. This build forecloses none of them.
- **The usage tests are left alone** because none of their reds is real. Weight: small; forecloses nothing.
- No test was changed, so the commit under packages/turns, the five repeats and `moxi-dev check --static` on changed files were not needed and were not run.

## The cloud session

- The notes copy: /home/user/moxi-notes, beside the checkout; 839M and 39,902 files. I can't tell from here how long the clone took. Read in notes/designs/browser-tests-word-dates-by-their-own-clock: cloud-prompt-b1.md, brief-b1-build-1.md, note-b1.md, scope.md, probe.md, base-b1-1.md, lead-notes.md, round-note.md, slices-b1.txt. Also read: notes/designs/python-tests-word-dates-by-their-own-clock/b1-build.md. Nothing I was sent to was missing. There is no design.md; scope.md is the scope.
- Not done here that the lead's computer does:
  - the moxi rounds commands (claim, next, check, merge-target, finish; no switch was added);
  - the Windows and macOS runs;
  - the commit step with `moxi repo rules` (no code commit was made);
  - the skills. CONTRIBUTING.md stood in for them, and it decided nothing here because no code changed.
- Installed or worked around:
  - uv's system certificates, the checker user, tini and faketime: about 3 minutes;
  - Chromium 1243 linked as Playwright's 1248: 1 minute;
  - the base commit, which the first fetch did not bring. A fetch by SHA did. Under a minute.
  - The scratch plugin, about 25 minutes. Its first child form also wrapped `subprocess.Popen`, which put the xdist worker itself under faketime and gave the shell an offset of +0s. I found that from a spawn log and dropped the wrapper.
- Times (UTC): first command 17:48:26; last push about 18:45. Of that wall time, about 45 minutes were test runs.
- Tokens, taken 18:40 UTC from /root/.claude/projects/-home-user/a1bcc6dc-7ce6-5c62-bf5f-493aea2d7c53.jsonl: input 147, cache read 7,529,782, cache creation 109,186, output 41,568; 77 requests.
- The scratch plugin, logs and probes stay in /home/checker in this container and are lost when it goes.

## Hand-in

state: done
left: packages/sessions/tests/test_browser_list.py::test_each_row_keeps_its_facts_on_one_line_from_1280_px_up[12-hour], real and red on main from Dec 31, 18:30 UTC until Jan 9 in Asia/Kolkata. A fix in the tests alone is not possible within the scope's limits; the choices are under Decisions. Check it with `uv run --locked python -m pytest -m browser -n 2 packages/sessions/tests/test_browser_list.py -k one_line_from_1280`.
owed:
- Windows: `uv run --locked python -m pytest -m browser -n 2 packages/sessions/tests/test_browser_list.py packages/usage/tests/test_browser_overview.py packages/usage/tests/test_browser_windows.py` at the real time (two runs, one package each)
- macOS: the same
- Firefox and WebKit: the same with `--ui-browser firefox` and `--ui-browser webkit`
- the render set and a look at its pictures: not made here

No code commit is on claude/cloud-build-btd-b1. The branch holds only the cloud notes and this report.
