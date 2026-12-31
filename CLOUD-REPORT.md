# Python and browser tests that word a date: build of B1, S1

No change under packages/*/src or packages/*/web/src: tests alone. The comms change is a commit of its own and the last code commit, so it can be left out.

## S1: tests that word a 2026 day hold their own clock

Commits:
- d70b9da94 `tests: cache's lowered date and Home's project days hold a 2026 clock` (packages/cache/tests/test_times.py, packages/projects/tests/test_browser_home_projects.py)
- 79765cd8e `comms: the tests of shown days hold a 2026 clock` (packages/comms/tests/test_times.py, packages/comms/tests/test_attributed_read.py): under packages/comms, last, separable.

Each changed test, with the clock it was red at (red at Jan 2, 2027, 12:00 UTC; green at the real time, Dec 31, 2026 ~16:00 UTC, at the base):
- cache test_times.py::test_the_lowered_date_uses_the_date_form: expected "on Nov 8", got "on 2026-11-08". Now holds `time.time` on its own moment AT (monkeypatch, put back by pytest).
- comms test_times.py::test_held_and_frame_times_use_the_settings ("had stopped at Nov 8 7:33 PM") and ::test_history_helpers_use_the_settings ("Nov 8 7:33:09 PM  ready"): hold `time.time` at AT + 30 days (AT itself would be today and drop the day).
- comms test_attributed_read.py::test_the_read_answers_no_more_than_history_already_shows[mock|local]: history line "Nov 8 7:33:09 PM"; holds `time.time` at the rig clock + 30 days around the history call. The rig's `clock=` for the CLI was tried first: history's `times.near` does not read it.
- projects test_browser_home_projects.py: ::test_the_projects_row_orders_by_last_activity_and_fits_one_row[12-hour|24-hour] and ::test_with_launcher_orders_by_running_then_launches_then_added_in_at_most_two_reads[12-hour|24-hour] (page clock was `kit.noon(zone)`, today's noon: "added 2026-12-23" for "added Dec 2[234]"), and ::test_failed_or_old_launcher_reads_fall_back_with_no_home_error (no page clock). Each page now gets `page.clock.set_fixed_time` on noon of Dec 31, 2026 in the shown zone (a new file-local `_noon_after_the_seed`), the day these tests passed on.

How the clock was set:
- libfaketime, `FAKETIME_DONT_FAKE_MONOTONIC=1 faketime -f "@2027-01-02 12:00:00"`, TZ=UTC, around the whole `uv run ... pytest`. With the monotonic clock faked, xdist workers and waits hang; with it real, runs finish, but `time.sleep` raises `OSError: [Errno 22]` in many tests (comms, launcher, rounds, memory, cloud, browser teardowns), git children and file times disagree with the faked clock, and the browser kept the real clock (the test kit's browser start does not carry LD_PRELOAD: a services test showed "Sat 5:29 PM" for a moment a minute before the faked now).
- A scratch pytest plugin (`-p shiftclock`, PYTHONPATH in the scratch folder, never committed) shifting `time.time` and `time.time_ns` in the test process, and with SHIFT_PAGES=1 calling `context.clock.install(time=...)` on every new Playwright context (a test's own `set_fixed_time` still wins). Its first form also replaced `datetime.datetime` and `datetime.date`; that broke isinstance checks (cache: 190 reds) and was dropped. Children, file times and `datetime.now` keep the real clock under it, which gives reds of its own (below).
- A red was counted as one by the date when its assertion text shows the short form against the dated form (or the reverse), and checked once more at the real time.

The search and the files run:
- Short date (`\b(Jan|...|Dec) [0-9]{1,2}\b`) in packages/*/tests/*.py: 26 files (18 test files and kits outside the browser files, 8 browser files). Holding 2026: 490 files. Union: 495; 463 without the browser files.
- The 22 non-browser short-date files, one by one, under faketime at Jan 2, 2027 and at the real time: 41 reds at Jan 2, 0 at the real time. By the date: cache test_times (1), comms test_times (2), comms test_attributed_read (2). The rest: faketime's sleep error (comms attributed_read), git children under faketime (repo test_commit_records, 19), lock and file ages (usage test_connector, 2).
- The 463 files by package under faketime, -n 2: browsers 11 failed/208 passed; cache 2/546; cloud 95/615; comms 406/2030; connector 395 passed; directories 3; launcher 176/6546 (+146 errors); memory, moxi, moxi-dev, notes, publishing, repo, services, statusline, ui, turns, usage each with reds; rounds cut at its 590 s bound. A search of every log's assertion lines for a short date or a dated form found none that is the wording, beside the files above.
- The 463 files by package under the plugin (time.time only), -n 2: browsers, cache, connector, directories, projects, publishing, secrets clean; cloud 19 (trigger_check freshness, watch: stamps from the real clock), comms 3 (posture, opencode home: real-clock message stamps), memory 39 (file times), moxi 1, moxi-dev 5 (temp sweep ages), notes 4 (handoff cap: `datetime.now` against the shifted clock), repo 5 (git children). Each of these passes under faketime or reads a child's or a file's time; none is a worded date. launcher ended with a crashed worker (4 failed, INTERNALERROR); rounds cut at 400 s at 45 %; the sweep was stopped at sessions, so sessions, slots, statusline, tunnel, turns, ui and usage did not run under the plugin (they did under faketime).
- Browser, Chromium: the 8 short-date browser files under faketime (pages on the real clock): projects 3 red by the date (above), repo, rounds and services only sleep-error and moment-mismatch reds. With the page clock installed at Jan 2, 2027 (plugin): projects green after the fix (46 passed; one run of the five had one red that the next run and a -k run did not repeat); rounds -k ruling 10 passed; usage's three files 3 failed, 50 passed (below); sessions test_browser_list 14 failed, 32 passed (grouping by day and the when filter; its sessions' times come from files and records the plugin does not shift, so not yet told apart).

The changed files at the four clocks (plugin; for projects the page clock too; Dec 31, 2026, 12:00 UTC is before the real time, and the shell's sign-in refuses a clock moved back, answering 403, so for projects that clock moved only the page):
- comms test_times.py + test_attributed_read.py: 41 passed at each of real, Dec 31 12:00, Jan 1 00:30, Jan 2 12:00.
- cache test_times.py: 4 passed at each.
- projects test_browser_home_projects.py (-m browser, -n 2): real 46 passed; Dec 31 12:00 (page only) 46 passed; Jan 1 00:30 1 failed, 45 passed (before the last fix: the page with no clock); Jan 2 12:00 46 passed after it.
- comms test_attributed_read -k no_more five times under -n 2: 2 passed each time.
- ruff and `moxi-dev check --only names` on the four files: pass. `moxi-dev check --static`: exit 0 (run before the projects edit).

What could not run under a set clock, and why: tests that sleep under libfaketime (OSError 22 from time.sleep), tests whose children (git, helper processes) or file times read the real clock, and pages under faketime (the browser kept the real clock). These were read under the plugin instead, where the reverse holds: children and file times stay real.

For the next slice: none; this is the only slice.

## Decisions

- The comms fixes hold `time.time` a month after the test's moment rather than on it: on the moment itself `near` drops the day ("today"). Weight: small; forecloses nothing.
- Projects' page clock is a fixed noon of Dec 31, 2026 in the shown zone, not today's noon: the seeded days are fixed days of Dec 2026. Weight: small; the helper is file-local.
- No src change.

## The cloud session

- The notes copy: /home/user/moxi-notes beside the checkout; 837M, 39807 files; its clone time can't be told from here. Read: notes/designs/python-tests-word-dates-by-their-own-clock/cloud-prompt-b1.md, brief-b1-build-1.md, base-b1-1.md, note-b1.md, scope.md, lead-notes.md, round-note.md, slices-b1.txt. Nothing I was sent to was missing (there is no design.md; scope.md is the scope, as the prompt says).
- Not done here, that the lead's machine does: the moxi rounds commands (claim, next, check, merge-target, finish; no switch was added), the Windows and macOS runs, the commit step with `moxi repo rules` and its Commit-Check trailer (commits carry `[skip ci]` and no trailer), the skills (CONTRIBUTING.md was read instead; it decided nothing more here).
- Installed or worked around: uv's system certificates, the checker user, tini and faketime (about 3 minutes); Chromium 1243 linked as Playwright's 1248 (1 minute); faketime's hangs and sleep errors, and the scratch plugin and its page-clock form (about 40 minutes of runs and reading).
- Two runs overlapped once: a -k run of projects while the faketime browser run was in rounds, and a few one-file runs while the first plugin sweep ran; nothing else ran side by side.
- Times (UTC): first command 15:39:55; last push about 17:31. Of the wall time about 95 minutes were test and check runs.
- Tokens, taken 17:29 UTC from /root/.claude/projects/-home-user/7551a426-e48c-5c57-bd39-cd02a8b99a43.jsonl: input 294, cache read 18,697,254, cache creation 149,522, output 50,470; 153 requests.

## Hand-in

state: left
left: usage browser tests red with the page clock at Jan 2, 2027, 12:00 UTC, not yet told apart from the scratch clock's own reds: packages/usage/tests/test_browser_overview.py::test_the_calendars_month_names_and_the_pace_charts_end_labels_stay_clear[390] and [1280], packages/usage/tests/test_browser_windows.py::test_the_53_week_map_opens_sessions_over_the_day_picked; run each at the real time and with the page clock at Jan 2, 2027 (`uv run --locked python -m pytest -m browser -n 2 packages/usage/tests/test_browser_overview.py packages/usage/tests/test_browser_windows.py`, under a clock as above)
left: sessions test_browser_list.py, 14 red with the page clock at Jan 2, 2027 (day groups, the when filter, rows), not yet told apart from the scratch clock's own reds: `uv run --locked python -m pytest -m browser -n 2 packages/sessions/tests/test_browser_list.py`
left: rounds' 109 candidate files whole under a set clock (cut at their bound under both ways); its only short-date files, test_build_count.py and test_browser_page.py -k ruling, are green at Jan 2, 2027
left: the plugin sweep of sessions, slots, statusline, tunnel, turns, ui and usage (they ran under faketime only)
left: the whole suites of cache, comms and projects in capped runs, and `moxi-dev check --only lint` and `--static` at the tip
owed:
- Windows: `uv run --locked python -m pytest packages/cache/tests/test_times.py`; `uv run --locked python -m pytest -n 2 packages/comms/tests/test_times.py packages/comms/tests/test_attributed_read.py`; `uv run --locked python -m pytest -m browser -n 2 packages/projects/tests/test_browser_home_projects.py`
- macOS: the same three commands
- Firefox and WebKit: `uv run --locked python -m pytest -m browser -n 2 --ui-browser firefox packages/projects/tests/test_browser_home_projects.py` and the same with `--ui-browser webkit`
- the render set and a look at its pictures: not made here

The three commits are on claude/cloud-build-pwd-b1 after the base; comms' commit (79765cd8e) is the last code commit and can be left out.
