# B1 build report: phone-gateway-facts (cloud session)

Branch `claude/cloud-build-upp-b1`, base `a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`.
One package changed: `ui`. All five slices are built, each in one commit, each pushed
after its tests passed. No built web output changed.

| slice | commit | subject |
|---|---|---|
| 1 | `dd1958cc` | ui: check a pairing code on the gateway without spending it |
| 2 | `b1b9fe38` | ui: tell a revoked phone it was removed, from a list in the device file |
| 3 | `7e84b199` | ui: say on sign-in begin that a revoke ended the phone's session |
| 4 | `302f69db` | ui: let a signed-in phone read the name it was paired under |
| 5 | `a8fe91fa` | ui: mark the gateway's refusal of a session, and no other answer |

Every run below was made in this cloud sandbox (Linux, 4 cores, Python 3.12, as the
non-root user `checker`), from the repository's root, bounded with
`timeout -s INT -k 30 N`. "Plain suite" means
`uv run --locked python -m pytest packages/ui/tests -n 2 -q -p no:cacheprovider`, which
deselects the browser, slow, build and live tests. No test was red at any point at a
commit, so no red was compared with the base.

**The Android widget's second build is not on the base.** `Device` at the base has no
field beyond `person`, and the log has no commit of it. This build stands on the base as
it is. Whichever lands second must keep both: that build's new device fields, and
`removed` in `_parse`, `_dump` and `Devices._change` (every write goes through
`_change`, which carries the list).

## Slice 1: `is_live` and `POST /api/pair/check` (design 2.1)

Commit `dd1958cc`.

**Built**
- `session.py`: `Tickets.is_live(ticket)`. Same name and shape rules as
  `redeem_with_person` (a 43-character token), reads the record with `_ticket_record`,
  unlinks nothing, does not sweep.
- `gateway/access.py`: `PAIR_CHECK = "/api/pair/check"`, in `OPEN_PATHS` and in the
  route table as an act like begin. `{"code"}` gives 200 `{"live": bool}`. A body that
  is not an object of exactly `code` is 400, a body over begin's 4 KiB cap is 413 (as
  begin answers), no address is 503. No audit row, no state. A code of the wrong type
  or shape is `live: false`, not 400, as begin answers 403 and not 400 for one.
- `CHANGELOG.md`.

**Tests added**
- `test_session.py`: `test_is_live_reads_a_ticket_and_spends_nothing`,
  `test_is_live_says_no_for_a_ticket_file_that_cant_be_read`.
- `test_gateway_access.py`:
  `test_a_check_says_whether_a_code_is_live_and_leaves_it_redeemable`,
  `test_a_check_of_an_expired_unknown_or_misshapen_code_says_not_live`,
  `test_a_malformed_check_is_a_400_and_no_address_a_503`,
  `test_a_checked_code_never_reaches_a_log_line_or_an_audit_row`; one line added to
  `test_the_credential_classes`.

**Runs**: the two files, 103 passed. Plain suite: 2193 passed, 16 skipped (212 s).
`moxi-dev check --only names packages/ui`: exit 0. ruff on the touched files: passed.

**The next slice must know**: nothing.

## Slice 2: the removed list and finish's `reason` (design 2.2, 2.3)

Commit `b1b9fe38`.

**Built**
- `gateway/devices.py`: `Removed(device, credential, at)`, `REMOVED_LIMIT = 20`.
  `_parse` returns `(devices, removed)`; a `removed` key that is not a list, or an entry
  that is not exactly those three keys with the right types, is left out and the
  devices load. `_dump` always writes `removed`, cut to the newest 20. The format
  number stays 1. `Devices.read()` gives both from one read, and `([], [])` for a file
  that is missing or can't be read; `all()` is `read()[0]`. `_change` carries the list
  through every write; `revoke` appends the entry in the write that deletes the device.
  A device that `add(replaces=...)` deletes is not put on the list.
- `gateway/access.py`: `_finish_signin` reads devices and list once. A credential of no
  device that the list holds: audit `revoked`, 403 `{"reason": "removed"}`. It is said
  where the device lookup already was: after the challenge's expiry check and before
  the assertion is verified. `_revoked` and `_known` are gone, from `tick`, `revoke`
  and `_finish_pairing` too.
- `README.md` (the `revoke` row and a paragraph), `CHANGELOG.md`.

**Tests added or changed**
- `test_gateway_access.py`: `test_an_unknown_or_revoked_passkey_is_refused` is replaced
  by `test_an_unknown_passkey_is_refused_with_no_body` and
  `test_a_revoked_passkey_is_told_it_was_removed[desk|cli]`. New:
  `test_a_passkey_revoked_before_a_restart_is_told_it_was_removed`,
  `test_removed_is_said_before_the_assertion_is_checked_and_after_the_challenge`,
  `test_every_other_refused_sign_in_has_no_body` (wrong origin, stale, replaced,
  unreadable file),
  `test_a_removal_pushed_out_by_twenty_later_ones_is_refused_with_no_body`,
  `test_a_phone_paired_anew_after_its_removal_signs_in`,
  `test_revoking_notes_the_device_on_the_removed_list_in_the_same_write`,
  `test_the_removed_list_keeps_the_newest_twenty`,
  `test_every_other_write_carries_the_removed_list`,
  `test_a_malformed_removed_key_or_entry_is_dropped_and_the_devices_load` (5 cases),
  `test_a_file_written_without_the_removed_list_loads_and_gains_it`,
  `test_a_file_that_is_missing_or_cant_be_read_gives_no_devices_and_no_list`.
- `test_gateway_cli.py`: `test_devices_lists_and_revoke_deletes_and_writes_its_row`
  also asserts the entry `moxi ui gateway revoke` leaves.

**Runs**: `test_gateway_access.py`, `test_gateway_cli.py`, `test_gateway_phone.py`: 141
passed. Plain suite: 2210 passed, 16 skipped (209 s). names: exit 0. ruff: passed.

**The next slice must know**: `Devices.read()` is the one read `tick` should use for
the live devices and the list together.

## Slice 3: `on_dropped`, the record and begin's `ended` (design 2.3)

Commit `7e84b199`.

**Built**
- `session.py`: `SessionStore.end_owners(which, *, on_dropped=None)`.
  `on_dropped(dropped)` gets the `(id hash, owner)` pairs, called under the store's
  lock, only when at least one session ended. See decision 1 below for the prune.
- `gateway/access.py`: `ENDED_LIMIT = 64`. `Access._removed` maps an id hash to the
  time its note ends (`MAX_AGE` after the removal), under a lock of its own that is
  never held while the store is called. `revoke()` notes every session it ends;
  `tick()` reads devices and list once and notes the ended sessions whose owner is on
  the list. `Access.ended(headers)` answers `"removed"` or None from the request's
  cookie. `POST /api/signin/begin` answers `{"options", "ended"}`.
- `README.md`, `CHANGELOG.md`.

**Tests added or changed**
- `test_session.py`: `test_end_owners_tells_on_dropped_the_pairs_before_any_watch`,
  `test_end_owners_leaves_a_session_past_its_limits_out_of_the_dropped`.
- `test_gateway_access.py`: `test_a_sign_in_begin_stores_nothing_and_a_finish_signs_in`
  also asserts the whole body. New, all through `POST /api/signin/begin`:
  `test_begin_says_removed_for_a_session_the_desk_revoked[True|False]`,
  `test_begin_says_removed_for_a_session_a_revoke_from_another_process_ended`,
  `test_begin_says_removed_for_every_session_of_the_revoked_device_only`,
  `test_begin_says_nothing_for_an_aged_session_revoked_later`,
  `test_begin_says_nothing_for_an_aged_session_whose_revoke_the_tick_finds`,
  `test_begin_says_nothing_for_a_signed_out_session_revoked_later`,
  `test_begin_says_nothing_for_a_session_of_a_stale_device`,
  `test_begin_says_nothing_for_a_session_of_a_replaced_device`,
  `test_begin_says_nothing_when_the_device_file_cant_be_read`,
  `test_begin_says_nothing_for_a_cookie_no_session_ever_had`,
  `test_the_note_of_a_removed_session_lasts_as_long_as_a_session_may`,
  `test_at_most_sixty_four_removed_sessions_are_remembered`,
  `test_a_removed_session_is_noted_before_its_watch_fires`,
  `test_a_restarted_shell_says_removed_only_at_the_passkeys_tap`.

**Runs**: `test_gateway_access.py`, `test_session.py`: 137 passed. Plain suite: 2227
passed, 16 skipped (206 s). names: exit 0. ruff: passed.

**The next slice must know**: nothing.

## Slice 4: `GET /gw/phone` (design 2.4)

Commit `302f69db`.

**Built**
- `gateway/router.py`: `PHONE_PATH = "/gw/phone"`, a `read` entry in
  `GatewayRouter.entries` whether or not the acts mount, so gate 4 asks for the cookie
  and the key. The router answers it itself, off the event loop: `{"name"}` of the
  device whose session asks, or an empty 403 when the session's device is no longer
  in the file. A stale device still reads its name until the tick ends its session.
  The desk's table is untouched.
- `README.md`, `CHANGELOG.md`.

**Tests added or changed**
- `test_gateway_redact.py`:
  `test_the_phone_reads_its_own_name_whether_or_not_the_acts_mount` (acts on and off,
  an ASCII and a non-ASCII name; its audit row holds the path and device, not the name),
  `test_each_phone_reads_its_own_name`,
  `test_the_phones_name_needs_the_cookie_and_the_key`,
  `test_a_device_that_is_gone_gets_a_403_for_its_name`,
  `test_a_stale_device_still_reads_its_name_until_its_session_ends`; `/gw/phone` added
  to the paths of `test_every_answer_the_router_builds_carries_the_gateway_policy`.
- `test_gateway_pwa.py`: `/gw/phone` added to `_MARKED_PATHS`.
- `test_router.py`: `test_the_desk_has_no_path_for_a_phones_name`.

**Runs**: `test_gateway_redact.py`, `test_gateway_pwa.py`, `test_router.py`: 142
passed. Plain suite: 2236 passed, 16 skipped (213 s). names: exit 0. ruff found one
bool parameter in a new test; the test was changed and ruff passed, and the file ran
again (105 passed) because the test changed.

**The next slice must know**: the 403 for a device that is gone is built by the router,
so slice 5's strip must leave it unmarked.

## Slice 5: the marked refusal and its strip (design 2.5)

Commit `a8fe91fa`.

**Built**
- `loopback/server.py`: `guard` reads the profile once into `standing`; when the
  refusal is gate 4's and `standing.kind == "gateway"`, its 403 carries
  `Moxi-Refused: session`. Every other refusal, and every refusal on the `browser` and
  `upstream` profiles, is as before.
- `gateway/router.py`: `REFUSED_HEADER = b"moxi-refused"`. `GatewayRouter.__call__`
  wraps `send` so the header is taken out of every answer it sends, in any case of
  letters: its own answers, a module's read and file by the proxy, the shell's page and
  the push channel. `Access.layer`'s own answers (pairing, sign-in, sign-out) never
  set the header.
- `docs/loopback.md` (the gateway profile), `README.md`, `CHANGELOG.md`.

**Tests added**
- `test_gateway_redact.py`:
  `test_the_checks_refusal_of_a_session_carries_the_mark` (a read with no cookie, with
  no key, a file, the push stream with no cookie and with no key, the phone's name, an
  act, a sign-out),
  `test_a_session_that_ended_gets_the_mark_however_it_ended[revoke|sign-out|stale|idle]`,
  `test_no_other_gates_refusal_carries_the_mark` (gates 1, 2, 3 and both of gate 5, with
  and without a session),
  `test_the_router_takes_the_mark_out_of_every_answer_it_sends` (a module's 403 and 200
  that set the header, a module's file, the shell's page, the gone device's 403, an act
  the router turns down),
  `test_no_sign_in_answer_carries_the_mark`.
- `test_loopback_server.py`: `test_guards_refusal_of_a_token_carries_no_refused_mark`.
- `test_router.py`: `test_the_desks_refusal_of_a_session_carries_no_refused_mark`.

With the mark and the strip both taken out by hand, six of these failed; they were put
back before the commit.

**Runs**: `test_gateway_redact.py`, `test_loopback_server.py`, `test_router.py`: 229
passed. Plain suite: 2246 passed, 16 skipped (221 s). names: exit 0. ruff on
`packages/ui/src/moxi_ui` and the seven touched test files: passed.

## The whole suite and the checks at the tip (`a8fe91fa`)

- **Plain suite, run detached** (no agent process above it, so nothing skips for
  that): 2246 passed, 16 skipped in 199 s. It was run once more after slice 5's own
  run for that reason only; no code changed between them. The 16 skips: 8 "no IPv6
  loopback", 6 Windows-only (file sharing, socket flags, access lists, the logon
  task), 1 "needs a login runtime directory" (`test_gateway_rules.py:178`) and 1
  "needs node and the root npm ci" (`test_web.py:291`).
- **Browser tests in Chromium** (`-m browser -n 2`, Playwright asking for revision
  1248, served by the preinstalled 1243):
  - `test_browser_gateway.py`: 22 passed, 2 skipped (52 s).
  - part a (borders, box, confirm, fetch_read, harness, home, home_facts, kinds, kit):
    146 passed (210 s).
  - part b (meter, modules, panels, pins, place, popover, push, rail, reading, row):
    225 passed (289 s).
  - part c (settings, settings_timed, shell, shots, squat, tabs, toggle, test_testing,
    test_testing_first_load): 212 passed, 7 skipped (484 s).
  - In all 605 passed, 9 skipped, none failed. The skip reasons were not printed.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times, reads, starts pass; 178 s). It printed `packages: none`:
  it compares with the local `main`, which here is not the build's base. `--static`
  takes no `--base`.
- `uv run --locked moxi-dev check --only lint packages/ui`: exit 0 (both import
  contracts kept, no undeclared dependency).
- No new or changed test waits on time, a process or a socket, so none was repeated
  five times.
- No file under `web/`, `page.py` or `pagehandlers.py` changed, so no render test is
  due from this stage.

## Decisions the design left open

1. **`end_owners` ends a session past its age or idle limit first, and leaves it out
   of the pairs and the count.** The design says begin answers null for an aged
   session. The store prunes lazily, so a session past its limit could still be in the
   store when its device is revoked, and would have been noted as removed. Weight:
   minor. It forecloses nothing; the one visible change is that the gateway's tick now
   also prunes expired sessions (their watches fire up to 2 s after the limit instead
   of at the next request).
2. **A check's answer for a code of the wrong type or shape is `live: false`, not
   400.** "Malformed body" is read as begin reads it: the wrong keys or not JSON.
   Weight: minor. Forecloses nothing.
3. **A body over 4 KiB is 413**, as begin answers it (the design names the cap, not the
   status). Weight: minor.
4. **Where finish says `removed`:** after the challenge's expiry check, before the
   assertion is verified, at the place the device lookup already stood. The design
   says only "before it checks the assertion". Weight: minor.
5. **A `removed` entry with any key beyond `device`, `credential`, `at` is dropped as
   malformed.** A later format that adds a key to an entry would lose those entries in
   this version (it costs only the words, as the design says of an older ui). Weight:
   minor.
6. **Begin's `ended` is `removed` when any session cookie of the request names a noted
   session**, key or no key: begin is an open route and reads no key. Weight: minor.
7. **`/gw/phone` answers a stale device its name** until the tick ends its session:
   the design refuses only "a device that is gone". Weight: minor.
8. **No new name in loopback's public API.** The header's name and value are a private
   constant in `loopback/server.py`; the gateway's router has its own
   `REFUSED_HEADER` for the name it drops, and the tests tie the two by behaviour. This
   was decided without the module-shaping skill, which is not in this sandbox, from
   `CONTRIBUTING.md` and the pinned surface test (`test_loopback_api.py`). New public
   names, all in ui's gateway: `access.ENDED_LIMIT`, `access.Access.ended`,
   `devices.REMOVED_LIMIT`, `devices.Removed`, `devices.Devices.read`,
   `router.PHONE_PATH`, `router.REFUSED_HEADER`; in `session`, `Tickets.is_live` and
   `end_owners`' `on_dropped`. Weight: normal: B5's client will read the header by its
   literal name. Forecloses nothing.
9. **The strip is in `GatewayRouter.__call__`, not in `mark`**, as the design's words
   say ("the gateway's router ... drops the header from every answer it sends").
   `Access.layer` answers its own routes before the router and never sets the header.
   Weight: minor.
10. **`Devices.by_credential` stays**, though nothing in ui calls it now (finish reads
    devices and list from one read). Taking a public method away was not asked for.
11. **Fifteen files changed, where the design counted 13.** The two more are
    `docs/loopback.md` and `tests/test_loopback_server.py`, for slice 5's guard change.

No switch was added: nothing here is off by default and nothing needs a step after
landing. No deploy step. No question for the operator.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout: 727M, 34877
files (tracked, the same count on disk outside `.git`). Its clone finished about 5 s
before this session's first command (`.git` written 10:12:15 to 10:12:18 UTC); how long
it took can't be told from here. Read, all under `notes/designs/ui-page-phone/`:
`cloud-prompt-b1.md`, `brief-b1-build-1.md`, `base-b1-1.md`, `note-b1.md`,
`slices-b1.txt`, `design.md` (whole); `b1-commission.txt` was compared with the brief's
block, and `lead-notes.md` was searched for calls on B1 (it holds none beyond the
commissioning line). Files sent to that were not there: none in the copy. The brief
also points at things outside it: earlier stages' build reports (there are none: B1 is
the first stage), the module-shaping and commit skills (not here, see below), and the
drawing under `~/crafts/moxi-ui/pages/phone/` (not in the copy; not needed, since B1
draws no screen).

**What this session could not do that a builder on the lead's computer does**
- The rounds commands (claim, next, check, merge-target, finish, switch): not run;
  there is no round store. No switch was due.
- The test machines: no Windows run on mini-2 and no macOS run on mac-1.
- The commit step: no `moxi repo rules`, so no Commit-Check line; the messages follow
  the repo's style with `[skip ci]` as their last line, under the identity this place
  already had.
- Skills: module-shaping and commit were not available; `CONTRIBUTING.md` was read in
  their place (decision 8).
- Firefox, WebKit, a render set, and a look at any picture.

**Installed or worked around**
- `native-tls = true` in `/etc/uv/uv.toml`, the user `checker`, uv and the CA bundle
  copied, tini from apt, the first `uv sync`: about 1 minute together.
- Every command ran through a wrapper that gives the checkout back to `checker`; uv
  then rebuilt and reinstalled the 29 workspace packages at the start of each run,
  about 20 s each time, some 10 minutes over the session.
- Playwright asks for Chromium revision 1248 and the sandbox holds 1243:
  `chromium-1248`, `chromium_headless_shell-1248` and `ffmpeg-1011` under
  `/home/checker/.cache/ms-playwright` are links to `/opt/pw-browsers`. Under a
  minute. The tests passed on it.
- Runs longer than 10 minutes were started detached with their logs under
  `/home/checker`; one foreground wait on such a log passed 10 minutes and the harness
  moved it to the background, where it ended by itself. Nothing is still running.

**Times (UTC)**: first command 10:12:20. Last push of code (slice 5) 10:47:27; the
report's push follows this file. Of about 61 minutes to the writing of this report,
about 50 were test and check runs.

**Tokens**, summed once per message id from this session's transcript (the newest
`.jsonl` under `/root/.claude/projects`), taken at 11:12:31 UTC, before this report was
written: input 133, cache read 11,821,799, cache creation 214,232, output 59,586, in 70
requests.

## Hand-in

state: done
left: none
owed: Windows run of the touched tests, on mini-2 from the repository's root: `uv run --locked python -m pytest packages/ui/tests/test_gateway_access.py packages/ui/tests/test_gateway_cli.py packages/ui/tests/test_gateway_phone.py packages/ui/tests/test_gateway_pwa.py packages/ui/tests/test_gateway_redact.py packages/ui/tests/test_loopback_server.py packages/ui/tests/test_router.py packages/ui/tests/test_session.py -n 2 -q`
owed: macOS run of the same tests, on mac-1 from the repository's root: `timeout -s INT -k 30 600 uv run --locked python -m pytest packages/ui/tests/test_gateway_access.py packages/ui/tests/test_gateway_cli.py packages/ui/tests/test_gateway_phone.py packages/ui/tests/test_gateway_pwa.py packages/ui/tests/test_gateway_redact.py packages/ui/tests/test_loopback_server.py packages/ui/tests/test_router.py packages/ui/tests/test_session.py -n 2 -q`
owed: ui's browser tests in Firefox: `timeout -s INT -k 30 3600 uv run --locked python -m pytest packages/ui/tests -m browser --browser firefox -n 2 -q`
owed: ui's browser tests in WebKit: `timeout -s INT -k 30 3600 uv run --locked python -m pytest packages/ui/tests -m browser --browser webkit -n 2 -q`
owed: the render step at the tip (a render set and a look at its pictures), though this stage changes no page file
owed: the stage's check, sent by the lead or the queue: `moxi rounds check moxi/ui-page-phone B1 --wait`
owed: the commit step's `moxi repo rules` over these five commits, which carry no Commit-Check line

All five slices of B1 are built, committed and pushed on `claude/cloud-build-upp-b1`,
tip `a8fe91fa` before this report's commit. The plain suite of ui and its browser tests
in Chromium pass at that tip, with the static and lint checks. The branch stands on the
base named above, not on `main` or on the round's own branch `phone-gateway-facts`: the
lead brings these commits there. The Android widget's second build was not on the base;
the note at the top of this report says what the second to land must keep. The
builder does not finish: the lead queues the check and the finish.
