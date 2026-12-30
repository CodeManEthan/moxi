# B4 build: the Connector page's reads of the call log (connector)

Branch `claude/cloud-build-upc-b4`, from the base `4deba3e786c73e6bd26651a0b2cd5288feddd501`
(the lead's branch name for it is `connector-page-log`; the brief's base commit
`83fac67ed7` is an ancestor). No slice of this stage was on the branch before this session:
`git log 83fac67..4deba3e` holds only other rounds' merges. Five slices, one commit each.
Every run below was on this cloud sandbox (Linux, 4 cores, as the user `checker`), at most
`-n 2`, one pytest run at a time. One package changes: connector.

## S1: the burn's row — `cd7ab3c86`

- `codes.py`: `Codes.miss()` gives None while the misses haven't reached `BURN_AFTER` in
  `BURN_WINDOW`; at a burn it drops every live code and gives their labels, None for one
  without a label, an empty list when none was live. It expires codes first, so a code
  past its life isn't counted as dropped.
- `page.py`: the `code-burned` row gains `dropped`.
- README (Signing in) and CHANGELOG say so.
- Tests: `tests/test_page.py::test_misses_burn_only_within_ten_minutes` (now None and
  `[None]`), `::test_a_burn_gives_the_labels_of_the_live_codes_it_dropped` (labels, an
  unlabelled code, an expired one left out, none live as `[]`),
  `::test_twenty_misses_burn_every_live_code` (the row's `dropped`);
  `tests/test_cli.py::test_log_shows_the_codes_a_burn_dropped` (text and `--json`).
- Runs: test_page + test_cli 58 passed; connector suite 1132 passed (26.7 s); names pass;
  ruff pass.
- Next slice: the digest keeps `code-burned` rows among the sign-in events.

## S2: the digest — `c8a4938f1`

- New `moxi_connector/uipagedigest.py`: `Digest(log_dir)` keeps per UTC day file (`Day`) its
  identity (`st_dev`, `st_ino` from `fstat`), the offset read, each granted tool call's time
  and line offset, the `request` ids of `tool-error` rows, counts of rows without a grant by
  class and minute (a per-minute summary at its `since` minute, an hourly one by its `since`
  hour and in no minute), the sign-in events (`EVENTS`) with their fields, the newest `check`
  row of each `url`, and the times of checks whose unsigned call got 401.
  `refresh()` opens, seeks, reads in 1 MiB chunks and closes each file; a line counts once it
  ends in LF; a bad line or non-object is skipped; a file that shrank or has another identity
  is read again from the start; a gone file is dropped. `lines(day, offsets)` reads the rows
  again, None when the file is gone or another one. `bounds(day, zone)` gives a day's start
  and end in the shown zone; `files_of` the UTC files it touches; `shared()` the page
  server's one digest; `row_class` the class the log collapses a row under.
- Tests, `tests/test_uipage_digest.py` (13): `test_a_first_read_keeps_what_the_reads_need`,
  `test_the_rows_of_a_call_are_read_again_at_their_offsets`,
  `test_a_second_read_takes_only_what_was_appended`,
  `test_a_half_written_line_is_read_whole_next_time`, `test_a_bad_line_is_skipped`,
  `test_a_file_that_shrank_or_was_replaced_is_read_again_from_the_start`,
  `test_a_pruned_file_can_be_deleted_between_two_reads_and_is_dropped` (the Windows proof:
  runs on every system), `test_no_file_is_held_open_after_a_read`,
  `test_a_calls_dir_that_isnt_there_holds_no_day`, `test_only_day_files_are_read`,
  `test_a_chunk_boundary_inside_a_line_loses_nothing`, `test_a_days_bounds_are_in_the_shown_zone`,
  `test_the_shared_digest_reads_the_call_log`.
- Runs: 13 passed; connector 1145 passed (28 s); names pass after two renames (MX3) and
  `log_dir`/`fh`; ruff pass.
- Next slice: the reads take `digests.shared().refresh()` and the day's `bounds`.

## S3: `GET /api/calls` — `534fa36f7`

- `uipage.py`: `CALL`, `CALL_FIELDS`, `CALLS`, the `day` query field `DAY` (a string of at
  most 10, optional), and the route.
- `uipagehandlers.py`: `asked_day` (today by default; a day that isn't `YYYY-MM-DD` is
  loopback's `BadRequest`, a 400), `ending` and `sent` (the design's two tables, first match),
  `read_calls`/`calls`, `oldest_kept` and `earlier` (kept days before `day` that hold a call,
  less one whose first or last hours fall in a UTC file older than the 30 kept). Each call is
  `{at, grant, label, app, client_name, kind, made, tool, title, provider, took_ms, ending,
  sent, refusal, fields}`; `fields` holds only the nine worded keys, each sent only in its
  type. Names come from the strict grants read; `title` from the answering server's
  `tools`.
- Tests, `tests/test_uipage_calls.py` (54 cases): `test_each_ending` (14: every row of the
  table and the order of first match), `test_whether_a_send_went_out` (14 rows × `send` and
  `send_and_wait`), `test_a_tool_error_row_fails_its_call_and_is_counted_once`,
  `test_a_tool_error_row_of_another_request_fails_nothing`,
  `test_a_tool_of_another_provider_named_send_is_no_send`,
  `test_a_cut_send_may_have_gone_out_and_failed_nothing_else`,
  `test_a_call_names_its_sign_in_and_carries_only_the_worded_fields`,
  `test_a_call_under_a_grant_the_file_no_longer_holds_has_no_name`,
  `test_a_tools_title_comes_from_the_answering_server`, `test_no_title_while_the_server_doesnt_answer`,
  `test_only_granted_tool_calls_of_the_day_newest_first`, `test_today_is_the_day_when_none_is_asked`,
  `test_earlier_lists_the_kept_days_before_that_hold_a_call`,
  `test_a_day_whose_first_hours_fall_in_a_pruned_file_is_left_out`,
  `test_a_day_that_isnt_a_date_is_refused`, `test_an_unreadable_grants_file_is_an_error`,
  `test_settings_that_cant_be_read_are_an_error`, `test_a_failure_names_only_its_class`,
  `test_a_file_replaced_between_the_digest_and_the_read_is_read_again`.
  `tests/uipage_kit.py` gains `log_rows` and `noon`. `test_uipage.py`'s tests over every
  route now cover `/api/calls` too.
- Runs: calls + page files 67 passed; connector 1204 passed (33.5 s); names pass; ruff pass.

## S4: `GET /api/refused` — `afaebf488`

- `uipage.py`: `KINDS`, `BUSIEST`, `CODES`, `CALLBACK`, `REFUSED` and the route.
- `uipagehandlers.py`: `parse_class`, `read_refused`/`refused`: `kinds` (`no-sign-in`:
  `mcp-401` less the day's checks whose unsigned call got 401; `bad-sign-in`: `authorize-4xx`
  and `token-4xx` but 421 and 429, less the day's `code-miss` rows; `turned-away`:
  `register-4xx` but 421 and 429; `slowed`: any 429), `ended_calls` (`mcp-401-ended`,
  `-revoked`, `-stale`; `expired` nowhere), `busiest` (the minute with the most `mcp-401`
  rows, from 10 up), `codes` (wrong codes by client: its name, never its id, when it
  registered, whether it holds a live sign-in, how many, first and last), `callbacks`
  (`register` events with `kept` 0: one per name and address, newest first, 5 at most) and
  `earlier`. Left out: `other-404`, any 421, `mcp-405`, `revoke-4xx`, the metadata pages, 5xx.
- Tests, `tests/test_uipage_refused.py` (22 cases): `test_an_empty_day_counts_nothing`,
  `test_each_kind_counts_its_classes`, `test_what_is_no_try_at_a_sign_in_or_a_call_is_left_out`
  (9), `test_calls_from_sign_ins_that_are_over_are_their_own_count`,
  `test_summaries_add_their_count_once_by_their_since`, `test_the_doors_own_check_is_not_counted`,
  `test_wrong_codes_are_by_client_and_not_bad_sign_ins`, `test_the_busiest_minute_is_from_ten_up`,
  `test_callbacks_are_one_per_pair_newest_first_five_at_most`,
  `test_earlier_lists_the_days_before_that_hold_a_refusal`, `test_a_day_that_isnt_a_date_is_refused`,
  `test_an_unreadable_grants_file_is_an_error`, `test_a_failure_names_only_its_class`,
  `test_classes_read_as_route_status_and_why`.
- Runs: refused + page files 30 passed; connector 1226 passed (34.2 s); names pass; ruff pass.

## S5: the Door's `last_check`, `burned`, `unsigned`, `check`, `edge`; the timed test — `473c7a0d9`

- `uipage.py`: `LAST_CHECK` `{at, passed, failed, unsigned_status}` joins `DOOR_PARTS` after
  `last_use`.
- `uipagehandlers.py`: while the switch is on, the Door reads the digest (`_log_facts`): the
  newest check of the address set, today's burns, and the misses and redemptions of the
  window before them; with it off no day file is opened. New faults in 4.1's order, which is
  now `still-on`, `unsigned`, `no-answer`, `unknown`, `tunnel-record`, `no-address`,
  `other-address`, `forwards`, `check`, `port`, `edge`, `provider`, `no-tools`, `no-gate`,
  `row`, `stale`, `grants`, `burned`, `reuse`:
  - `unsigned`: the last check's unsigned call got a 2xx; its time and "If you don't know
    why, shut the door."; fix `moxi connector check`.
  - `check`: any other failed check, "At <time>, <step in 6.5's words>." (`register`: the
    connector's server didn't take the check; `reach`: the address didn't reach this
    connector; `unsigned`: got status N, not the refusal an app needs / didn't connect).
  - `edge`: Cloudflare or a typed address while the last check didn't fail; "No check has
    run." or "The last check passed, at <time>."
  - `burned`: today's newest burn; line one names the labelled codes dropped; line two who
    typed how many (the client's name, or `an app`), over how long, until when, and `Nobody
    got in.` only with no `code-redeemed` in the 10 minutes before; fix `moxi connector code
    --label L` through `moxi.terminal.pasted_line` for the first labelled code dropped.
  The Snapshot it builds now carries the last check.
- The timed test, `tests/test_uipage_timed.py` (marked `slow` and `timed`, as comms'
  `test_page_ceilings.py`), with `tests/uipage_timed_child.py`: each test runs five page
  servers one after another, each a new process with no digest, serving the page through
  loopback's strict app in the test's fenced environment; the slowest counts, held times
  `timed_slack()`. `test_the_first_read_of_thirty_days_is_in_time` (30 days × 2,000 rows,
  limit 5 s), `test_a_refresh_after_a_hundred_rows_is_in_time_and_within_the_memory_budget`
  (0.2 s; rss by ui's `starter.sample`, the figure ui's list of page servers gives, against
  120 MiB), `test_the_first_read_of_a_64_mib_day_is_in_time` (5 s). A read is the page's
  round: `/api/door`, `/api/calls`, `/api/refused`. Run it alone with
  `uv run --locked python -m pytest packages/connector/tests/test_uipage_timed.py -m slow -s -q`.
- Other tests, `tests/test_uipage_door.py`: `test_a_typed_address_is_its_source_and_edge`
  now expects `edge`; new `test_no_check_has_run`,
  `test_the_last_check_is_the_newest_of_the_address_set`,
  `test_a_failed_check_of_an_address_no_longer_set_is_no_fault`,
  `test_a_failed_check_names_its_step` (5), `test_an_unsigned_call_that_got_a_2xx_is_its_own_fault`
  (2), `test_unsigned_comes_before_the_servers_faults`,
  `test_a_failed_check_for_each_kind_of_address` (tailscale, cloudflare, typed),
  `test_the_check_comes_before_the_port`,
  `test_the_edge_says_when_the_last_check_passed_or_that_none_has_run` (2),
  `test_tailscale_has_no_edge_fault`, `test_with_the_switch_off_no_day_file_is_opened`,
  `test_a_burn_today_says_who_typed_and_what_was_dropped`,
  `test_a_burn_with_a_code_redeemed_before_it_doesnt_say_nobody_got_in`,
  `test_a_burn_that_dropped_no_labelled_code_gives_no_command`,
  `test_a_burned_codes_command_runs_as_it_is` (a space, each quote, `$`, a backslash, a
  leading `-`), `test_a_burn_of_several_labelled_codes_names_them_all`,
  `test_a_burn_of_another_day_is_no_fault`, `test_a_burn_comes_before_reuse`.
- README (Commands: the log's day files, and that a reader holds no file open) and
  CHANGELOG.
- Runs: door + page 92 passed; connector 1257 passed (34.8 s); names pass; ruff pass.

**The timed figures, this machine** (the cloud sandbox, 4 cores; five page servers each):

| measure | limit | slowest of five | the five |
|---|---|---|---|
| first read, 30 days × 2,000 rows | 5 s | 0.333 s | 0.324, 0.333, 0.330, 0.327, 0.330 |
| refresh after 100 rows | 0.2 s | 0.043 s | 0.037, 0.039, 0.040, 0.042, 0.043 |
| rss after the refresh | 120 MiB | 51.6 MiB | 50.3 to 51.6 MiB |
| first read, one 64 MiB day | 5 s | 1.058 s | 1.058, 1.021, 1.039, 1.044, 1.029 |
| rss after the 64 MiB day | 120 MiB | 46.2 MiB | |

All inside the limits, so no budget of `uipage`'s own is needed.

## Hand-in checks, at `473c7a0d9` (the tag fix after it touches one test name)

- connector whole suite (plain pytest): 1257 passed (34.8 s); base: 1130 passed.
- connector `-m browser` (Chromium): 1 passed (3.0 s).
- Five repeats at `-n 2` of the page's test files with the timed tests
  (`test_uipage_timed.py`, `_digest`, `_calls`, `_refused`, `_door`, `test_uipage.py`,
  `-m "not browser and not build and not live"`): 197 passed each time (15.4 to 17.2 s).
- `moxi-dev check --static` and `--only lint`: see "The check" below.

## Decisions the design left open

1. **`Codes.miss` gives the labels or None** — light, forecloses nothing. It gave a bool; a
   burn now gives a list (possibly empty), and no burn None.
2. **`moxi connector log` prints `dropped` as `register`'s `dropped` is printed** (the
   generic `key=value`, a Python list) — light; `--json` gives the JSON list.
3. **The digest's file identity is `(st_dev, st_ino)`** from `fstat` of the open file —
   light. A file replaced by one with the same number and a size past the offset would be
   taken as appended to; a shrink is caught.
4. **A row's class is rebuilt from the row** (`route`, `status`, `refused_why`; `register`
   for a registration), as the writer collapses it — light.
5. **`/api/calls` asks the control socket for the tools' titles** — medium. A server that
   hangs makes the read wait up to `checks.ASK_WAIT` (2 s); nobody listening is at once.
   `title` is null while it doesn't answer.
6. **An unreadable grants file or settings make `/api/calls` and `/api/refused` `error`**,
   with their fixed lines, rather than calls without names — medium; follows section 4's
   "the reads that need it answer `error`".
7. **A malformed `day` is a 400** (loopback's `BadRequest` naming `day`) — light.
8. **The shapes B7 will draw** — medium, for B7: `kinds` is a table of the four counts (0
   included; the page leaves zeros out under rule 2); `busiest` `{at, count}`; `codes`
   `{client_name, registered, signed_in, misses, first, last}`; `callbacks` `{client_name,
   app_address, at}`; `last_check` `{at, passed, failed, unsigned_status}`. On an error
   `kinds`, `ended_calls` and `busiest` are null and the lists empty.
9. **Refused's `earlier`** — medium: a kept day before that holds any counted kind, an ended
   call, a wrong code, a burn or a refused callback.
10. **`burned` names today's newest burn only**; with several labelled codes dropped it names
    them all and its fix is the first's — light. `two` names each client by the name it
    gave, `an app` without one.
11. **`unsigned`, `check`, `edge` and `burned` show only while the switch is on** — light:
    the table doesn't mark them as off rows, and with the switch off no day file is opened.
12. **Times in a fault's words are `moxi.times.moment`**, made on the server in the shown
    zone, as the doctor's check line is — light.
13. **The timed test serves the page in a fresh process through loopback's strict app, not
    through ui's runner** — medium, forecloses nothing: the runner serves only a module whose
    announcement names `PAGE`, which comes in B8. Each run is still a new process with no
    digest, measured by ui's own `starter.sample`. Once B8 announces the page, the child can
    start the runner instead.
14. **The timed test is marked `slow` and `timed`** — light, as comms' page ceilings: a
    plain run and `moxi-dev check` leave it out; `pytest -m slow` or `moxi-dev timed` run it.
15. **`fields`' `identity` and `facilitate` carry no mark; `recipients` is `redact`** —
    light: names typed by people are cut by the gateway, as section 8 marks names.
16. **No render test** — this stage changes no ui page file (no `web/`, no ui page); the
    one change in `page.py`, the OAuth sign-in page, is a field of a log row.

**A gap for the lead** (not built): 4.1 says `burned` "shows on its own day, then only in
Refused's earlier days", but 4.5's answer has no field for a burn. A burn day is listed in
Refused's `earlier`; whether `/api/refused?day=` should carry the day's burns (and in what
shape) is the lead's call before B7.

No switch was added and no deploy step is needed: nothing is announced.

## The check

- `moxi-dev check --static` at `473c7a0d9`: exit 1, `tags fail`: one test constant, `T0`,
  read in `[T0]` as a tag (`tests/test_uipage_digest.py:65`). Renamed `START` in
  `ceb6ae5cf`. At `ceb6ae5cf`: tags, refs, names, ruff, release, pronouns, times, reads and
  starts pass (195.2 s); `machine` failed only on this report, then uncommitted, for naming
  the sandbox's test user's home folder; that wording is fixed here, and the code holds no
  machine text.
- `moxi-dev check --only lint` at `473c7a0d9`: exit 1, `lint fail (moxi-dev)` only:
  moxi-dev's `tests/test_kit.py:960` imports `_wmi` (DEP001), a file this build didn't touch
  and red at B3's tip as well. connector's import contracts and deptry pass.

## The cloud session

**The notes copy.** `/home/user/moxi-notes`, beside the moxi checkout; 745 MiB, 35,818
files outside `.git`. It was there before my first command, so I can't tell how long its
clone took. Nothing in it was changed. Read, under `notes/designs/ui-page-connector/`:
`cloud-prompt-b4.md`, `brief-b4-build-1.md`, `base-b4-1.md`, `note-b4.md`, `b3-build.md`,
`lead-notes.md` (from "Told to fleet-lead" to its end, the lines naming B4), and of
`design.md` the head, sections 1, 2 (2.1 to 2.5), 3, 4 (opening, 4.1 to 4.5), 6.1, 6.5 and
9 with the data block. Sent to and not there:
- the drawing `~/crafts/moxi-ui/pages/connector/` (the design's opening): not in the copy;
  not needed, this stage draws nothing;
- `b4-build.md` (the brief's report, and its earlier slices' sections): not there, since no
  slice was built before; this file stands for it;
- the module-shaping and commit skills (the commission's checklist, the repo's lines): not
  here. I read the repo's ways from `CONTRIBUTING.md`'s rules as B3's report states them
  and from the code: names with units and one word per concept (MX3 fixed), CHANGELOG
  bullets at the top of `Unreleased`, no version changed, shared lists one per line in
  sorted order (`__all__`), new public surface (`uipagedigest`, the new handlers and
  shapes) kept to what the design names.

**What this session could not do.**
- The rounds commands (claim, next, check, merge-target, finish, switch): no round store.
  No switch to record.
- The test machines: no `mini-2`, no `mac-1`, no `moxi remote run`. Owed below.
- The commit step: no `moxi repo rules`, so no Commit-Check line; messages follow the log's
  style, end `[skip ci]`, and were made under the identity this place had.
- Skills: none here; see above.
- Firefox, WebKit, a render set: not tried.

**Installed or worked around.**
- uv's `native-tls`, the `checker` user, uv and the CA bundle copied for it, the checkout
  handed over, `tini` by apt: about 1 minute, in the background while I read.
- The first `uv sync --locked`, inside the baseline run: under a minute.
- Playwright asks for Chromium revision 1248 and the place has 1243: three symlinks under
  the test user's `~/.cache/ms-playwright`. Under a minute.
- A foreground command ends at 2 minutes here, so `--static` and the five repeats ran in
  the background with their logs in the test user's home, and I waited on them. Nothing of
  mine still runs.

**Times (UTC, 2026-12-29/30).** First command 23:16:20. Slices pushed 23:23, 23:29, 23:34,
23:38, 23:49. The tag fix pushed 23:56; this report's push follows at about
00:02 on 2026-12-30. Of about 46 minutes, test and check runs took about 17: the connector
suite seven times (4 min), the timed test once alone (15 s), the five repeats (1.5 min),
names six times (3 min), `--static` twice (6.5 min), lint once (1.5 min), the browser test
and single files (under 1).

**Tokens** summed from this session's transcript
(`/root/.claude/projects/-home-user/<session>.jsonl`) once per message id, taken at 00:00:10
UTC on 2026-12-30: input 238; cache read 22,242,678; cache creation 245,132; output 99,558;
126 requests.

## Hand-in

state: done
left: none
owed: Windows run of connector's suite, on mini-2 in the job's own folder: `uv run --locked python -m pytest packages/connector -n 2 -q`; it holds the Windows proof `tests/test_uipage_digest.py::test_a_pruned_file_can_be_deleted_between_two_reads_and_is_dropped`
owed: macOS run of the same, on mac-1: `uv run --locked python -m pytest packages/connector -n 2 -q`
owed: the timed test on mini-2 and mac-1, as a job of its own (five page servers a test, the slowest counting): `uv run --locked python -m pytest packages/connector/tests/test_uipage_timed.py -m slow -s -q`, or `uv run --locked moxi-dev timed --package connector`
owed: Firefox and WebKit runs of connector's browser test (Chromium passed here): `uv run --locked python -m pytest packages/connector -m browser --ui-browser firefox -n 2 -q` and the same with `--ui-browser webkit`
owed: the scoped check at the tip, by the lead or the queue: `moxi rounds check moxi/ui-page-connector B4 --wait`
owed: the lead's call on the `burned` gap (a burn's day on `/api/refused`) and on decisions 5, 8, 9 and 13

The stage is built in five slice commits, `cd7ab3c86`, `c8a4938f1`, `534fa36f7`,
`afaebf488`, `473c7a0d9`, and one test fix, `ceb6ae5cf`, on `claude/cloud-build-upc-b4` from the base `4deba3e7`. Changed
test files: `tests/test_page.py`, `tests/test_cli.py`, `tests/test_uipage_door.py`, and new
`tests/test_uipage_digest.py`, `tests/test_uipage_calls.py`, `tests/test_uipage_refused.py`,
`tests/test_uipage_timed.py`, with the helpers `tests/uipage_kit.py` and
`tests/uipage_timed_child.py`. The builder does not finish: the lead queues it. Nothing of
mine is running, and nothing is uncommitted but this report, which is the branch's last
commit.
