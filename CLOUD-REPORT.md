effort: high

# Cloud report: browsers, an agent's request for a person act

Nothing here changes how the person's own commands work: the person's own command at
their own terminal still goes through `approval.gate` alone, reads no request, and never
loads the launcher or comms (a test holds the launcher to raising if it is touched). The
state a request needs is read lazily, only for an agent.

## Start commit

`2bd5ace0227373e32633bdb0eef88db33030fa82` (on `origin/ci/queue-2bd5ace02273-874`, below its
tip), checked out as the build branch. `git log -1`: the merge of
`git-call-loadout-sessions`, 2026-12-24.

The start commit had none of this: no `requests` module, no `--request` option, no
launcher link. `records.Approval` already had its `request` kind (request id, words,
pointer, who answered and when), and `AuditLine` already required that an approved
request's line name the agent, so `records.py` needed no change.

## The launcher's contract as read

Read `packages/launcher/src/moxi_launcher/approvals.py` whole. The code and the text agree
on the six calls. Notes where the code says more than the text:

- **A no-door outcome's line says the request "waits as ID, untold"** (it comes from
  `allow.NoDoor.problem`). browsers ends that row with `end_approval`, so it can't be
  answered later by surprise, and shows the row's own `why` (for example "comms is not
  installed") instead of that line, which would no longer be true.
- **On Windows the launcher's command looks different.** `Approval.command`, and the
  "approved: run ..." words the launcher tells the asker (`told_words`), come from
  `moxi_launcher.approvals.command_of`, which calls `moxi_launcher.api._shell_command`
  (api.py, around line 1283). That quotes every word after the program
  (`moxi 'browsers' 'clear' 'work' '--request' 'ID'`). The core's `pasted_line` leaves
  plain words bare and uses its legacy form for some arguments. Everything browsers
  prints comes from `approval.command_line`, which is `pasted_line`. The launcher was not
  changed.
- Interface 12 is what browsers loads. It offers `end_approval`, `words_limit`,
  `Approval.replies` and `.door`. The extra is `moxi-launcher>=0.1.5,<0.2`, the same range
  services' and comms' `launcher` extras give for it.

## What was built, file by file (15 files, one commit)

- `src/moxi_browsers/requests.py` (new): `State` (an act's words after `moxi browsers`,
  the state parts by name, and the lines that show them; `digest()` hashes the act, its
  arguments and every part). A state builder for each act: `add_state`, `retire_state`,
  `clear_state`, `open_state`, `close_state`, `network_state`, `repair_state`,
  `shim_state`, holding the parts the table names. `words_of` writes the words the person
  is asked: what the act does, its command, each part, the agent's session, the
  one-use sentence, and a last `check:` line of 12-hex hashes of the act and of each
  part. `differs` reads that line back, so a stale refusal names what moved without a
  request store of browsers' own. `launcher()` is `moxi.modules.load("launcher",
  interface=12)` with every call present, and `reach()` adds comms being installed.
  `ask` raises `Withheld` with exit 75 and the id, or the old refusal with the reason.
  `read` reads the answer: 75 while it waits, exit 3 for no, expired, past its time,
  used, ended, unknown, or another act. `Granted.take` compares the digest under the
  mutex, then `use_approval`. `Granted.free` calls `free_approval`. `log` writes the
  refused audit lines.
- `approval.py`: `gate` is unchanged. Added `Pending`: the person's approval, or an
  agent's refusal that `settle(state)` turns into a request or into the yes to
  `--request`. Added `person_act`, which is `gate` wrapped into a `Pending`.
- `cli.py`: `--request ID` on each person act. Each verb reads its state before it asks,
  and reads it again under its mutexes before `take` and before the first write. The
  existing `_gate` seam is kept, since current tests hook it. `_freeing` gives the yes
  back on a refusal that comes before anything was written. `open` refuses `--request`
  without `--person`, and `close` of the session's own open refuses `--request`; both
  exit 2. An approved `open --person` prints that it is the person's, with no endpoint.
- `launch.py`: the supervisor's spec carries the asker (`by`, `session`, `harness`) of an
  approved person's open. Its `close` lines name the agent with the request's approval,
  as `AuditLine` requires. Without it, the supervisor's close line would name the person with a
  request approval, which `AuditLine` refuses.
- `doctor.py`: a `requests` row (`ok`, or `off` with the reason and
  `moxi install launcher`). The holds and audit rows name the agent's way too while that
  row is `ok`, and name `NO_TERMINAL` only while it isn't.
- `module.py`: `OPTIONAL["launcher"]`, and the module text.
- `pyproject.toml`: the `launcher` extra.
- `uv.lock`: only the new optional link. The uv here (0.11.32) wrote `revision = 3`;
  line 2 was put back to `revision = 5` by hand, and `uv lock --check` passes.
- `tests/conftest.py`: an autouse `no_launcher` (no test reaches the launcher installed
  beside browsers; it returns the shipped `requests.launcher`), `launcher_stand_in`, and
  `FakeLauncher`.
- `tests/test_requests.py`, `tests/test_requests_cli.py` (new).
- `tests/test_contract.py`: the optional set is now `{"comms", "launcher", "turns"}`.
- `tests/test_audit.py`: the `doctor.CHECKS` list now holds `requests` after `audit`.
- `README.md`: a new "An agent's request" section with the act and state table, a line
  under the commands table, and the doctor paragraph. `CHANGELOG.md`: one Unreleased
  entry.

The two test files outside the 13 named (`test_contract.py`, `test_audit.py`) pin the
optional-link set and the doctor's rows. That makes 15 files, the limit.

## Tests added and what each proves

All of these are red at the start commit: `moxi_browsers.requests`, the conftest stand-in
and `--request` don't exist there.

`tests/test_requests_cli.py` (the commands, against the stand-in):

- `test_an_agents_clear_asks_the_person_and_changes_nothing`: exit 75; no change; the
  request's module, command and digest; the words hold the act, its state, the session
  and the `check:` line; the refused audit line keeps the id.
- `test_the_request_and_the_command_after_a_yes_are_the_cores_pasted_lines`: both lines
  come from `pasted_line`.
- `test_an_act_that_is_already_so_asks_nothing`: exit 0, and the launcher is never called.
- `test_asking_again_gives_the_same_request_back`.
- `test_a_yes_does_the_act_once_and_the_audit_keeps_the_answer`: the done line is by
  agent-a with session and harness, and its approval holds the id, the words, the
  message id, who answered and when. The same id again is refused as used.
- `test_no_answer_yet_waits` (75, no use tried); `test_a_no_is_refused_with_the_persons_words`;
  `test_a_request_not_answered_in_time_is_refused`; `test_a_yes_past_its_time_is_refused`.
- `test_a_changed_argument_or_another_act_is_refused`: `--signed-in-by-hand` added, and a
  clear's id given to retire. Each is refused, nothing is used and nothing changes.
- `test_another_modules_request_and_an_id_that_isnt_there`.
- Changed state, each refused and named, with nothing changed:
  `test_a_hold_lifted_and_set_again_makes_a_clear_stale` (and a refused `stale:` line),
  `test_a_changed_config_entry_or_accounts_make_a_clear_stale`,
  `test_a_changed_config_entry_makes_a_retire_stale`,
  `test_an_add_asks_and_a_changed_store_or_computer_makes_it_stale` (accounts, machine id,
  then done with `register` by the agent),
  `test_a_changed_network_or_recorded_networks_make_record_network_stale`,
  `test_a_changed_damaged_audit_makes_a_repair_stale` (then a repair done on a yes),
  `test_a_changed_file_among_the_shims_makes_a_shim_stale`,
  `test_close_of_another_sessions_open_asks_and_a_new_open_makes_it_stale`.
- `test_two_requests_for_one_profile_the_first_done_makes_the_second_refuse`.
- `test_a_change_refused_before_it_was_written_gives_the_yes_back`: shim's install refused,
  so the yes is unused again.
- `test_a_command_that_dies_after_the_mark_leaves_the_yes_used`.
- `test_without_the_launcher_the_refusal_is_todays_with_the_reason`: the exact text from
  before, plus one reason line, for both asking and `--request`.
- `test_with_no_door_the_refusal_is_todays_and_the_untold_row_is_ended`.
- `test_words_longer_than_the_launcher_takes_ask_nothing`.
- `test_the_persons_own_command_acts_at_once_and_a_waiting_request_goes_stale`: no
  launcher call, a terminal approval, and the waiting request is then stale.
- `test_the_persons_own_command_needs_no_launcher`.
- `test_request_is_refused_where_the_act_is_no_person_act`.
- `test_an_approved_open_for_the_person_gives_the_agent_no_endpoint`: a real supervisor
  and the stand-in browser. No endpoint is printed, the owner is the person, there is no
  debugging port, the open line is by the agent with the request's approval, and the
  supervisor's own close line names the agent and the request.

`tests/test_requests.py` (units):

- The digest covers the act, the arguments and every part. The words hold their parts.
  `differs` names each part. Each act's state has the parts its table row names. A whole
  audit's digest is not part of a repair's state, so a refused line appended to it can't
  make a request stale.
- `test_the_launcher_not_installed_too_old_or_without_the_calls`: absent, broken at
  interface 12, missing `use_approval`, and whole.
- `test_reach_needs_the_launcher_and_comms`.
- `test_the_doctor_names_both_ways_only_while_a_request_can_reach_the_person`.
- Taking once, two tickets of one yes (one acts), a moved state (refused, not used),
  free only after a use, how an agent with no comms name is named, and that the person's
  ticket reads no state.
- With the launcher's own `approvals` in the test's home and a made door
  (`importlib.import_module`, skipped where the launcher isn't installed):
  `test_the_launchers_approvals_carry_a_request_and_its_yes_is_used_once`,
  `test_the_launchers_approvals_refuse_another_modules_id`,
  `test_the_launchers_approvals_of_two_takers_at_once_one_acts` (two threads at a barrier;
  the launcher's guarded write lets one take it),
  `test_the_launchers_approvals_free_a_use_and_end_an_untold_request` (no comms: the old
  refusal, and the row reads `ended`).

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12)

| Run | Result | Wall time |
|---|---|---|
| packages/browsers, whole default suite at the start commit | 751 passed, 31 skipped, 1 failed | 22.6 s |
| packages/browsers, whole default suite at the end | 798 passed, 31 skipped, 1 failed | 20 s |
| packages/browsers `-m browser` (PLAYWRIGHT_BROWSERS_PATH = a folder of symlinks named for build 1248, pointing at the installed 1243) | 1 passed (`test_watch_integration.py::test_the_watch_holds_every_page_a_driver_reaches`) | 6 s |
| the two new files, five times under `-n 2` | 47 passed each time | 2.36 s, 2.36 s, 3.90 s, 2.41 s, 2.46 s |

- The one failure, before and after, is `tests/test_network_live.py::test_this_systems_routes_read_cleanly`:
  "this computer's IPv6 route can't be read ([Errno 95] Operation not supported)". This
  sandbox can't read an IPv6 route and has no IPv4 router. It is the sandbox, not this
  build.
- The 31 skips are Windows- and macOS-only tests (`test_shim_windows.py` and others like
  it) on Linux.

Static checks, from the repo root:

- `moxi-dev check --only lint` fails only for moxi-dev, on the known deptry `_wmi` finding
  in `packages/moxi-dev/tests/test_kit.py`. browsers passes: import-linter and deptry,
  inside and outside tests. It first found the new tests importing `moxi_launcher`
  directly, against the contract that another module is reached only through
  `moxi.modules.load`. The tests now import the launcher's modules by name, as conftest
  already does for turns.
- `moxi-dev check --static` (642 s) found MX3 names (`folder`), one FBT001 and one raw
  stamp in request text, all in my files. All were fixed. `--only names`, `--only ruff`
  and `--only times` over packages/browsers then exit 0 with no findings. The rest of its
  output was notes that fail nothing (unread files) and findings in other packages'
  files (comms, slots), left alone. The whole `--static` run was not repeated after the
  fixes.
- `uv lock --check` passes.

## Decisions the brief left open

1. **How a stale refusal names what differs (minor).** The words end with a `check:` line
   of short hashes of the act and of each part. browsers keeps no request store, and the
   launcher keeps only the words and the digest, so this line is how the earlier state is
   compared part by part. The person sees that line. This forecloses nothing.
2. **`by` for an agent with no comms name (minor).** `AuditLine` refuses `unknown` with a
   request approval, so such an agent is `session:<id>`, or `agent` when no session was
   found.
3. **The doctor's door (minor).** The launcher's API offers no way to test its door
   without sending. The row is `ok` with the launcher at interface 12, its calls, and
   comms installed; the door itself is tried when a request is sent.
4. **No mutex held at the compare for `repair-audit` and `shim` (minor).**
   `audit.repair` takes every profile's mutex itself and refuses one already held, and
   `shim` has no mutex. The state is read again and compared just before the use.
5. **No free after a repair's use (minor).** A `Busy` from `_stop_agent_opens` or
   `audit.repair` can't be told apart from a partial write, so the yes stays used and
   the agent asks again.
6. **Refused lines (minor).** They are written only while the audit is whole (intact, no
   repair owed). So an `add` with no audit yet, and every `repair-audit` request, leave no
   line. A refused `register` line names no profile (the name goes in `detail.name`),
   because `History.registered` counts a register line whatever its result.
7. **`--request` given by the person at their own terminal (minor).** It is ignored: the
   command acts at once, as their own.
8. **An act already done, run with `--request` (minor).** It exits 0 and leaves the
   request unused (not ended). The yes can only act again if the exact state it was asked
   in comes back.
9. **`open` without `--person`, and `close` of the session's own open, given
   `--request` (minor).** Both exit 2: neither is a person act.
10. **A "they can say yes to you here" line (minor).** The request's text gives it only
    when the launcher's `typed_yes()` says such a yes can be found.

None forecloses later work.

## Deploy steps for the lead

None: no config, no setting and no store migration. To use it, install the launcher
beside browsers (the new `moxi-browsers[launcher]` extra) with comms.

## Before the local checks

- `uv.lock` line 2 was put back by hand to `revision = 5`. A local `uv lock` with a newer
  uv should leave it as it is.
- Owed: every test file added or changed, run on Windows and macOS:
  `tests/test_requests.py`, `tests/test_requests_cli.py`, `tests/conftest.py`,
  `tests/test_contract.py`, `tests/test_audit.py`. The approved-open test starts a real
  supervisor and the stand-in browser. The real-approvals set needs the launcher installed
  beside browsers, and is skipped otherwise.
- `tests/test_watch_integration.py -m browser` ran here and passed with the symlinked
  Chromium. Run it on a machine with the pinned build too.
- **The live trial, owed after the install:**
  1. Install `moxi-browsers[launcher]` with comms, with the launcher's allow list door set
     (the connector identity or the operator lane), and register a profile with a hold:
     `moxi browsers add ...`, then let an agent's open set a hold, or hold one by hand.
  2. Run `moxi doctor browsers` and check that the `requests` row reads `ok`.
  3. In an agent session, run `moxi browsers clear NAME`. Expect exit 75, a request id,
     "Nothing has changed yet", and a message at the door with the act, the hold ids, the
     config entry, the accounts and the `check:` line.
  4. As the person, answer with a plain yes at the door, or run
     `moxi launcher answer ID yes` at their own terminal.
  5. In the agent session, run `moxi browsers clear NAME --request ID`. Expect exit 0 and
     the hold cleared. `moxi browsers audit NAME --json` shows a done `clear` line by the
     agent, whose approval holds the id, the words, the message id or terminal pointer,
     who answered and when.
  6. Run the same command again with the same id. Expect exit 3, "its yes was used
     already".
  7. Run the same with `open NAME URL --person`. The window opens on the person's screen,
     and no DevTools endpoint is printed.
  8. On Windows, note how the launcher's own "approved: run ..." line looks beside
     browsers' printed line (see above).

## The scan

The scan's exit code and output are in the final message, since they come after this
commit.
