# Build report: stage B2, the connector's refusal facts

Branch `claude/cloud-build-upc-b2`, base `a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`.
Built in a cloud session, not on the lead's computer; what that changes is in "The cloud
session" below. No earlier slice was on the branch and the round folder held no
`b2-build.md`, so nothing was carried over.

## Slice 1: B2, the whole stage

**Commit** `d466eee4ddb188ed4bd6b431cdb3d40f0949f7f9`, "connector: say on a call's row why
it was refused". The connector package alone.

### What it built

The design's four parts, 2.1 to 2.4. No page, no web source, nothing of 2.5.

1. **A refused call's code on its row (2.1).** `Tools.call_tool` (`app.py`) writes it in
   one place, once `_answer` has returned: on an error result `call.fields["refusal"]`
   is the code `to_mcp` puts in the answer (the result's own, or `tool-error`); on any
   other result the key is taken out. Both read the code from one small function,
   `_refusal_code`. `refusal` is not in `HOST_FIELDS`, so a provider's
   `ctx.log(refusal=...)` still passes, and the connector's value replaces it.
2. **A call under a sign-in that has ended (2.2).** `oauth.py`:
   `Provider.load_access_token` asks `_refused_why` for the first cause that holds, in
   the order of `REFUSED_WHYS` (`revoked`, `ended`, `stale`, `expired`), and on a cause
   writes `refused_grant` and `refused_why` into the fields of the request's call. It
   reaches them through the context variable `_REFUSED_ROW`, which the guard sets around
   the SDK's `AuthenticationMiddleware` (`_noting_refused`); `CALL` is still set only
   after the guard. `grant` stays null. `Front._log` collapses such a row under
   `mcp-401-<why>`. Both names joined `HOST_FIELDS`. A token a refresh has replaced, and
   one of a grant already dropped from the file, still leave a stranger's row.
3. **A tool's title (2.3).** Each entry of `tools` in `Control.status` has `title`, the
   tool's own or null. `moxi connector status --json` passes the process's answer on
   whole, so it shows there.
4. **What the check's unsigned call got (2.4).** `probe.Step` has `status`; the verb's
   `check` row has `unsigned_status`, the HTTP status the call without a sign-in got, or
   null when it got none (it didn't connect, or the check stopped before it).

Docs in the same commit: the module texts of `app.py`, `calllog.py`, `control.py`,
`oauth.py` and `probe.py`; the call-log section of `docs/security.md`; one CHANGELOG
bullet under Unreleased. The README was left alone (the design gives it to B8).

### Files

`src/moxi_connector/`: `app.py`, `calllog.py` (text only), `cli.py`, `control.py`,
`oauth.py`, `probe.py`, `provider.py`. `docs/security.md`, `CHANGELOG.md`. Tests: new
`tests/test_row_facts.py`; changed `test_calllog.py`, `test_cli.py`, `test_control.py`,
`test_drain.py`, `test_identities.py`, `test_join_read_tools.py`, `test_seam.py`,
`test_withheld.py`.

### Tests by name

New, in `tests/test_row_facts.py`:
- `test_a_refused_tool_calls_row_holds_the_answers_own_code` (7 cases: a tool's own
  code, an error without a code, a tool that raises, one that answers no `Result`, a
  tool that logged another code, `unknown-tool`, `invalid-arguments`)
- `test_an_answer_that_is_no_refusal_leaves_no_code_on_its_row` (2 cases)
- `test_a_tool_may_still_log_its_own_refusal_field`
- `test_the_first_cause_that_holds_names_the_refusal`
- `test_a_key_has_no_expiry_of_its_own_but_ends_stales_and_is_revoked`
- `test_a_call_with_an_expired_token_names_its_grant_and_expired`
- `test_a_call_under_a_revoked_sign_in_says_revoked_whatever_its_token` (2 cases)
- `test_a_call_under_a_sign_in_past_its_life_says_ended`
- `test_a_call_under_a_stale_sign_in_says_stale`
- `test_a_refused_key_is_marked_as_a_sign_in_is`
- `test_a_token_no_grant_holds_leaves_a_strangers_row`
- `test_only_the_guard_of_mcp_marks_a_refused_token`
- `test_one_request_never_inherits_anothers_mark`
- `test_a_flood_of_each_kind_is_summed_under_its_own_class`
- `test_the_log_shows_a_refused_calls_code_and_an_expired_tokens_cause` (the stage's
  done-when for the log, through `moxi connector log` and `log --json`)

New elsewhere:
- `test_control.py::test_status_gives_each_served_tool_its_title_or_none`
- `test_cli.py::test_the_check_row_holds_what_the_call_without_a_sign_in_got` (5 cases:
  let in with 200, a 401 without the challenge, a good 401, a 502, no connection)
- `test_cli.py::test_a_check_that_never_reached_the_address_holds_no_status`

Changed, because they pin what this stage changes:
- `test_seam.py::test_the_host_fields_are_the_request_rows_own` (the two new host fields)
- `test_control.py::test_status_tells_the_origin_the_port_and_the_providers`,
  `test_withheld.py::test_the_control_status_names_the_withheld_tools`,
  `test_cli.py::test_status_json_of_a_running_process` (each tool entry has `title`)
- `test_cli.py::test_check_passes_when_the_probe_reaches_this_door`,
  `::test_check_fails_when_an_edge_answers_in_the_doors_place` (the row's status)
- `test_calllog.py::test_a_read_tools_fields_pass_the_log_and_land_on_its_row`,
  `test_join_read_tools.py::test_each_call_log_row_carries_its_tools_fields_and_nothing_the_log_refuses`:
  the read tools log `refusal=None` on a success, and that key is now taken out of the
  row, as 2.1 says. Both asserted the key was there with None; they now assert it is
  absent. See decision 2.
- `test_drain.py::test_a_call_cut_after_the_drain_reports_what_it_did_and_settles_false`
  (the row says `restarting`),
  `test_identities.py::test_an_undeclared_provider_is_left_out_and_refused_for_a_key_or_a_named_grant`
  (the row says `identity-unsupported`)

### Runs

All in the cloud sandbox (Linux, 4 cores, Python 3.12), as the unprivileged user, each
bounded with `timeout -s INT -k 30`, one pytest at a time, `-n 2`.

| run | result |
|---|---|
| `uv run --locked python -m pytest packages/connector -n 2 -q` (first whole run) | 2 failed, 1029 passed, 29 s: the two pinned tests named above (`test_withheld`, `test_join_read_tools`), red because of this change, green at the base |
| the same, run again because those two tests were changed | **1031 passed**, 27 s |
| `uv run --locked python -m pytest packages/connector -m browser -n 2 -q` (Chromium) | **1 passed**, 3 s |
| five repeats of the tests added or changed that wait on a socket, a process or time (`test_row_facts.py test_control.py test_withheld.py test_cli.py test_drain.py test_identities.py test_calllog.py test_join_read_tools.py`, `-n 2`) | 202 passed, five times of five |
| `tests/test_row_facts.py` once more after a one-character fix in it (an `f` before a plain string) | 23 passed |
| `uv run --locked moxi-dev check --static` | exit 0: tags, refs, names, ruff, release, pronouns, machine, times, reads, starts pass |
| `uv run --locked moxi-dev check --only lint packages/connector` | exit 0: import contracts 2 kept, deptry clean in and outside tests |
| `uv run --locked moxi-dev check --only names packages/connector`, and `--only ruff` | exit 0 each, again just before the commit |

No test was red at the end. No timed test failed on its bound.

`moxi-dev check --static` printed `packages: none` because it compares with `main`,
which here is GitHub's old main; its steps still read the whole tree and passed. The
scoped check against the real base is the lead's `moxi rounds check`.

### What the next stage must know

- A row's `refusal` is now the truth about the answer: present with a code on a
  refusal, absent otherwise. A reader no longer needs to treat `refusal: null` as "not
  refused", though old rows in the 30 days of files still hold it.
- A hung-up call is the one exception: see decision 1. Read `dropped` for it.
- `REFUSED_WHYS` in `moxi_connector.oauth` is the ordered tuple of causes; the collapse
  classes are `mcp-401-` plus one of them.
- `probe.Step.status` is set on the `reach` step too, wherever a request got an answer.
- The old README text was not touched.

## Decisions the design left open

1. **A hung-up call's row usually has no `refusal`.** Weight: minor, but it differs from
   the design's list, which names `hung-up` among the codes the one place covers. The
   request's row is written when the request ends; when the caller hangs up, the door
   cancels the request first, and `_answer` returns the `hung-up` result afterwards or
   not at all (the handler's own task is cancelled and raises). I measured it on both
   existing hang-up tests: the row had `dropped: true` and no `refusal`, three runs of
   three. I did not reorder the door's hang-up path to change that: it is delicate, and a
   second write site would break "in one place". `call_tool`'s text says so. Forecloses
   nothing: B4's tables can read `dropped`, which is on every such row. If the lead wants
   `refusal=hung-up` on those rows, it is a small change in `Front.__call__`'s end, and
   a call for the lead.
2. **`refusal: null` leaves the rows of successful read-tool calls.** Weight: minor. The
   design says the key is taken out on any other result; the providers (memory, notes,
   sessions) log `refusal=None` on a success, so their success rows lose a null field.
   Two connector tests pinned the null and were changed. `calllog.detail` already left
   None out, so `moxi connector log` prints the same; `log --json` no longer shows the
   null. Forecloses nothing.
3. **`Step.status` on every step, and in `check --json`.** Weight: minor. The design
   says `probe.Step` carries the status to the verb. I named the field `status` and set
   it on both steps that make a request, so the field means the same on each; `register`
   and `note` have None. `check --json` prints steps with `asdict`, so each step there
   gains `status`. An added output field, nothing removed. Forecloses nothing.
4. **How the guard finds the call.** Weight: small. The design says the pair travels
   through a context variable the guard sets. The variable holds the call's `fields`
   mapping, found in the scope under the door's `CALL_KEY`; `Under.mount` imports that
   name from `app` at mount time (as it already imports `page` there), since `app`
   imports `oauth`. Forecloses nothing; moving `CALL_KEY` into `signin.py` later would
   remove the late import.
5. **The collapse class is built from the route and status, not written out.** The class
   is `<route>-<status>-<why>`, which is `mcp-401-<why>` in every case that can happen,
   since only the guard of `/mcp` sets the cause. Small. Forecloses nothing.
6. **`_refused_why` stays in `oauth.py`, private; `REFUSED_WHYS` is exported.** Without
   the module-shaping skill I kept the new public surface to one constant and three
   record fields, and put the helper beside its one caller. B3 or B4 can move it into
   `grants.py` if a second caller appears. Small.
7. **Docs.** I updated `docs/security.md`'s call-log section, because it lists what a
   row holds, and left the README to B8 as the design's stage table does. Small.

No switch was added: nothing is off by default, and nothing needs a step after landing.
No deploy step for the lead. No restriction or lost capability was shipped.

## The check result

Not run here: the scoped cloud check (`moxi rounds check moxi/ui-page-connector B2
--wait`) is the lead's or the queue's. The commit carries `[skip ci]`, so the push
started no workflow.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout. 727M on disk,
34,918 files outside `.git` (34,951 with it), at commit `0fdd093e`. It was cloned before
my first command, so I can't tell how long the clone took. Nothing in it was changed.
Read, all under `notes/designs/ui-page-connector/`: `cloud-prompt-b2.md`,
`brief-b2-build-1.md`, `base-b2-1.md`, `note-b2.md`, `lead-notes.md`, `slices-b2.txt`,
and of `design.md` the head, sections 1 and 2, section 9 and the data-block entries that
name B2; one grep of `design-records.md`.
Sent to and not there:
- The earlier stages' build reports in the round folder (the brief's repo lines): there
  are none (`b1-build.md`, `b2-build.md` absent). I could go on: B2 stands alone.
- The drawing `~/crafts/moxi-ui/pages/connector/` (named in the design's opening): not
  in the copy. Not needed: this stage draws nothing.
- The module-shaping skill (the commission's checklist) and the commit skill: not here.
  I read `CONTRIBUTING.md` instead; what I decided without them is decisions 4, 6 and
  the commit note below.

**What this session could not do.**
- The rounds commands (claim, next, check, merge-target, finish, switch): no round store.
  No switch needed recording.
- The test machines: no `mini-2`, no `mac-1`, no `moxi remote run`. Owed below.
- The commit step: no `moxi repo rules`, so the commit has no Commit-Check line. Its
  message follows the repo's log (a short subject, a plain body), ends with `[skip ci]`,
  and was made under the identity the place had.
- Skills: none loaded; see above.
- Firefox, WebKit, a render set, a look at a render picture: not tried. This stage
  changes no page file, so no render test was due.
- A live look at a real connector: none; every proof is a test over a door on loopback.

**Installed or worked around.**
- uv trusting the system certificates, the `checker` user, uv and the CA bundle copied
  for it, the checkout handed over: under 1 minute.
- `tini` by apt, in the background while I read: about 1 minute, no waiting.
- The first `uv sync --locked` (builds 29 workspace packages): about 1 minute.
- Playwright asked for Chromium revision 1248 and the place has 1243: two symlinks under
  `/home/checker/.cache/ms-playwright`. The browser test passed on it. A minute.
- `moxi-dev check --only` refuses `--base`; I ran it without. No time lost to speak of.

**Times (UTC, 2026-12-29).** First command 10:27:54. The stage's commit pushed at
10:43:17; this report's push follows it by a few minutes (its time is in the final
message's tip, not here, since the report is written before its own push). Of about 16
minutes to the first push, test and check runs took about 7: two whole suites (1
minute), the five repeats (1.3), `--static` (3), the single checks and lint (1.5).

**Tokens**, summed from this session's transcript once per message id, taken at
10:43:25 UTC, before this report was written: input 96; cache read 7,439,799; cache
creation 188,650; output 40,109; 50 requests.

## Hand-in

state: done
left: none
owed: Windows run of the package's suite, on mini-2 in the job's own folder: `uv run --locked python -m pytest packages/connector -n 2 -q`
owed: macOS run of the same, on mac-1: `uv run --locked python -m pytest packages/connector -n 2 -q`
owed: Firefox run of the package's browser test (untouched code; Chromium passed here): `uv run --locked python -m pytest packages/connector -m browser --ui-browser firefox -n 2 -q`
owed: the scoped check at the tip, by the lead or the queue: `moxi rounds check moxi/ui-page-connector B2 --wait`
owed: the lead's call on decision 1 (whether a hung-up call's row should carry `refusal=hung-up`)

The stage is built in one commit, `d466eee4`, on `claude/cloud-build-upc-b2`, which
starts at the base `a1b34f7`; the lead's branch for it is `connector-refusal-facts`.
The builder does not finish: the lead queues it. Nothing of mine is running, and nothing
is uncommitted but this report, which is the branch's last commit.
