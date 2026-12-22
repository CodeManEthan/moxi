effort: high

# Cloud report: turns' terminal host for Grok

- Start commit: `28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f` (it was there; no fetch by id was needed).
- Branch: `claude/cloud-tm-b1-terminal-host` (the session was given `claude/cloud-tm-b1-terminal-host-anf2ah`; the brief's name was used, as it says).
- Build commit: `1127e770edeafd5d76cf5144c9d6bc91633fad0d`, `turns: a terminal host that puts a text into Grok's own terminal`. This report is a second commit, `cloud report [skip ci]`.
- Built: yes. Whole turns suite green; static check green; lint green but for the known `_wmi` finding; scan exit 0.

## Files

The 16 of the brief:

| file | what |
|---|---|
| `packages/turns/src/moxi_turns/terminal/__init__.py` (new) | `rows()`, the doctor's rows for leaders left behind |
| `packages/turns/src/moxi_turns/terminal/host.py` (new) | the command, the launch, the endpoint's harness half (`TerminalHost`), the record of refs, the two calls, the end, the host's record and the sweep of what a killed host left. No Grok in it |
| `packages/turns/src/moxi_turns/terminal/grok.py` (new) | everything Grok's: flags, refusals, sandbox and shared-service readers, version, window and client command lines, lock, the client (`Way`) and the evidence |
| `packages/turns/src/moxi_turns/rpc.py` | `put_in` and `shown` handlers; `_by` takes a key |
| `packages/turns/src/moxi_turns/client.py` | `Session.put_in`, `Session.shown` |
| `packages/turns/src/moxi_turns/results.py` | capability `put-in`; `PutIn`, `Shown`; `PUT_IN_STATES`, `SHOWN_STATES`, `PUT_IN_CODES` |
| `packages/turns/src/moxi_turns/module.py` | `12,` in `INTERFACES` |
| `packages/turns/src/moxi_turns/doctor.py` | `"moxi_turns.terminal:rows",` in `ADAPTER_ROWS`, on its own line after the last |
| `packages/turns/pyproject.toml` | `moxi-turns-terminal-host = "moxi_turns.terminal.host:main"` |
| `packages/turns/contracts/socket-protocol.md` | capability row and sentence, two values, two methods in the table and a section, invalid params, answering threads, `transport` `terminal`, `stop_reason` |
| `packages/turns/tests/fake_grok_leader.py` (new) | Grok in its three roles |
| `packages/turns/tests/test_terminal_grok.py` (new) | the tests below |
| `packages/turns/tests/test_scripts_declared.py` | `HOSTS` gets the new script |
| `packages/turns/tests/test_contract.py` | `CAPABILITIES`, `ACP_CAPABILITIES`, `METHODS`, `VALUES`, `SAMPLES`, `INVALID_PARAMS`, `CAPABILITY_ROWS`; one special case in `test_the_table_and_the_values_agree` |
| `packages/turns/README.md` | section "The terminal host" before "Requirements", and one requirement line |
| `packages/turns/CHANGELOG.md` | one bullet, first under Unreleased |

Outside the list, each one line or rows only:

- `packages/turns/tests/test_doctor.py`: its pinned `module.INTERFACES == frozenset({2, ..., 9})` must hold 12, else it fails. It now reads `{2, 3, 4, 5, 6, 7, 8, 9, 12}`; 10 and 11 left out, as told. This test wants the exact set, so whichever of the 10/11 builds lands next changes the same line.
- `packages/moxi-dev/renames.tsv`: three `keep` rows for the capability name `environ` (old name in the table, as the other hosts' rows have it): `terminal/host.py`'s `can = frozenset({"environ", "put-in"})` and two lines of `test_terminal_grok.py`. The other leftovers (`_loaded`, `NAME`, `closed`) I avoided by naming (`_open_sessions`, `HARNESS`, `conn.reason is None`).

## Tests and proofs

`tests/test_terminal_grok.py` (44 test functions, 94 cases), with the fake in `tests/fake_grok_leader.py`. Orders are held by the fake's own events (`release`, `approve`, `sign_in`, `crash`, a marker file for the dying client) and by draining the host's own event queue, never by sleeps. The clock test moves the host's clocks; no test waits for time to pass.

| brief line / requirement | test(s) |
|---|---|
| 1. each line of part 6; prompt answer alone never `shown`; another text or session isn't | `test_a_text_put_in_is_taken_and_then_shown_once_it_comes_back`, `test_only_the_very_text_back_in_its_own_session_is_shown` (`none`, `altered`, `elsewhere` not yet; `split`, `no-index` shown), `test_a_queue_line_an_error_or_no_answer_is_not_yet` (`hold`, `drop`, `error`, `silent`), `test_a_prompt_refused_before_it_ran_gives_grok_s_own_words` |
| 2. client dies before, during, after; same ref again `taken`, no second write | `test_a_client_that_dies_around_the_text_leaves_one_copy_at_most[before/during/after]` (counts every `session/prompt` byte any client wrote) |
| 3. same words, new ref: old copy in a replay doesn't prove it, its own does | `test_an_old_copy_of_the_same_words_does_not_prove_a_new_ref[whole/no-index]`, `test_a_second_ref_with_the_same_words_waits_for_its_own_copy` |
| 4. `put_in` without text and each reason; never-had-it then refused; `shown` during `put_in` | `test_put_in_without_a_text_puts_nothing_in_and_says_why` (no-session, can, turn-runs, no-answer, which-session), `test_a_shared_background_service_is_refused_as_not_certain`, `test_after_never_had_it_the_ref_is_refused_for_good`, `test_shown_while_its_put_in_is_at_work_is_never_never_had_it` |
| 5. tool's reason in `put_in`, late in `shown`; error after a sign is not yet | `test_a_prompt_refused_before_it_ran_gives_grok_s_own_words`, `test_a_late_refusal_comes_back_in_shown`, `test_an_error_after_a_sign_that_the_text_was_taken_is_not_yet` |
| 6. text behind an approval open past 300 s ends `shown` | `test_a_text_behind_an_approval_open_for_hours_is_shown_at_last` (clocks of `host` and `grok` moved 301 s) |
| 7. approval, unknown request, failing handler: no reply, also at the end | `test_no_request_of_grok_s_gets_a_reply_of_any_kind` (every byte the client wrote is a request with a `method`; none has `result` or `error`) |
| 8. foreign session never prompted or loaded, also after restart; two new at once; `/clear`; a person's turn elsewhere; no `resident`, broken, missing list | `test_another_windows_session_is_never_loaded_or_prompted`, `test_two_new_resident_sessions_at_once_are_refused`, `test_after_clear_the_next_text_goes_to_the_new_session`, `test_a_turn_of_the_person_in_another_resident_session_is_followed`, `test_a_list_the_host_cannot_read_writes_nothing[no-resident/broken/silent]`; leader of another window: `test_a_leader_that_belongs_to_another_grok_window_is_refused` |
| 9. client has the window's environment; a leader the client started too | `test_the_client_and_a_leader_it_started_have_the_window_s_env` |
| 10. each flag of G by name, both spellings; part 4 refusals before any start but `--version`; the table's words | `test_each_flag_the_host_sets_or_that_fights_it_is_refused_by_name` (15 flags × 2), `test_a_subcommand_as_the_first_word_is_refused`, `test_a_short_flag_with_its_value_attached_is_refused_and_a_text_is_not`, `test_the_refusals_come_before_any_start_but_the_version_s`, `test_a_sandbox_profile_in_grok_s_config_is_refused`, `test_a_system_grok_was_not_tried_on_is_refused`, `test_the_exact_words_of_the_refusals`, `test_the_command_s_exit_codes_for_a_refusal`, `test_the_words_are_passed_on_untouched_after_the_host_s_own` |
| 11. window closed, hangup, SIGTERM, two signals, client's leader, killed host + new start; others left; doctor; sweep in between | `test_the_host_ends_its_leader_however_it_ends[window/hangup/term/two]` (host as its own process; window's exit code 7 comes back), `test_a_leader_the_client_started_is_ended_too`, `test_a_killed_host_s_leader_is_listed_then_ended_by_the_next_start` (doctor row, sweep of the dead endpoint's dir, then a new start), `test_another_host_s_leader_and_a_live_host_s_record_are_left`, `test_a_process_that_took_the_pid_lives_on` (another command line; a leader that started after the lock was written) |
| 12. watcher hears the person's turn and Moxi's, and after `/clear` in the new session | `test_a_watcher_hears_the_person_s_turns_and_moxi_s` |
| 13. found by pid, hello `put-in` + `environ`, `deliver` etc. refused with `capability`; existing harnesses refuse `put_in`/`shown` | `test_the_endpoint_is_found_by_the_host_s_pid_and_offers_put_in` (over the socket: `put_in`, `shown`, `deliver`, `steer`, `environ`), `test_no_existing_harness_offers_put_in`; in `test_contract.py`: `test_a_capability_the_session_lacks[put-in-*]` (three rows) |
| 14. Grok home byte for byte; no `grok leader kill` | `test_nothing_of_the_person_s_is_written_and_no_leader_kill_runs`; also `test_a_killed_host_s_leader...` |
| start text too long (C) | `test_a_start_text_too_long_is_refused_with_its_size` |
| systems constant (D) | `test_the_systems_grok_was_tried_on_are_linux_alone`, `test_a_system_grok_was_not_tried_on_is_refused` |
| outcomes (P) | `test_grok_s_stop_reasons_read_as_the_acp_host_reads_them`; end-to-end in the watcher test |
| socket path without Unix sockets (O) | `test_the_socket_lies_in_turns_runtime_dir_where_the_core_has_none` |
| wire shapes (J), invalid params | `test_contract.py`: `INVALID_PARAMS` (10 rows), `METHODS`, `VALUES`, `SAMPLES`, the document tables |
| one environment, no `MOXI_TURNS_GROK*`, no lifeline variable | `test_the_client_and_a_leader_it_started_have_the_window_s_env` |
| ref written before the write; taken once, never twice | the dying-client test, `test_a_prompt_refused_before_it_ran...` (`ref-ended` after a refusal) |

The fake plays the three roles from one file, by its words; all three write only in the test's state folder; it uses a loopback port written into a file of the socket's name where there are no Unix sockets; its leader writes its pid to the lock and `0` on SIGTERM; the window and the client start a leader when theirs goes (`restart_leader_by`); `leader_detach` makes the leader leave its starter's tree (POSIX).

### How each kind of test was made able to fail

- Mutations run against the finished code (each then restored and the file compared byte for byte with a backup):
  - the request handler answering (`return None` for `Reply()`): the no-reply test failed;
  - the index/copy rule removed from the match: 2 of the same-words tests failed (a first version of the old-copy test passed under this mutation, since a claimed index hid it; I rewrote it around a copy the person typed and a replay without an index, and it then failed);
  - `end_leaders` not ending: 5 leader tests failed;
  - no following of another session's turn: the follow test failed;
  - any ACP error read as the tool's refusal: the error-after-a-sign test failed.
- Real faults the tests found while I built: a refused ref answered `taken` again instead of `ref-ended` (order in `_again`); the client lacked the start mark `MOXI_STARTED_BY` that `spawn` adds to the window (now both come from the core's own `_lifeline_env` step); a person's short turn in another session could end before the list was read (now the `activity` in `sessions/changed` counts too); the client's reader met a stream closed under it (now the process ends first, then the connection).
- Refusal tests compare the table's exact words and read the fake's argv log, which records every process start; the file tests compare byte snapshots.

## Runs

All with umask 022, as a non-root user, from `packages/turns` unless said.

- `tests/test_terminal_grok.py`, five times under `-n 2` (final code): 94 passed each, 0 failed, 0 skipped; 16.50 s, 16.15 s, 16.40 s, 16.87 s, 16.43 s. Before the last renames, the same five runs (93 cases then): 93 passed each.
- `tests/test_contract.py` (socket tests changed), five times under `-n 2`: 121 passed each; 6.47 s, 5.19 s, 17.53 s, 5.47 s, 5.66 s.
- Whole `packages/turns` suite, default options, `-n 4`, one run: 5647 passed, 17 skipped, 0 failed, 4 warnings, 272.47 s (an earlier whole run before the renames: the same counts, 276.92 s). The 4 warnings are `PytestUnhandledThreadExceptionWarning` in `test_acp_copilot.py` and `test_acp_muse.py` (the ACP reader meeting a closed file), not in my tests. Browser tests not run (deselected by default; no page changed).
- No failures to check at the start commit.
- From the repo root: `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames, release, pronouns, machine, times, reads pass; 396.6 s). It first found five MX3 names in my test file and the rename leftovers above; fixed.
- `uv run --locked moxi-dev check --only lint`: exit 1, from `moxi-dev` alone: `tests/test_kit.py:868:12: DEP001 '_wmi' imported but missing from the dependency definitions` (the known one). turns' lint passed, its import contracts included.
- Scan: `timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from 28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f .` on the build commit: exit 0, no output. I also read my own diff for home paths, machine and user names and tokens: none.

## Decisions (each minor unless said; none forecloses a later step unless said)

- Refs end after any refusal: a ref refused once (for any code, not only after `never-had-it`) answers `ref-ended`; the brief's code list says "after this ref was refused". A caller sends the text again under a new ref. Minor.
- A second `put_in` of a ref still at work waits for the first, within the same bound, and then answers `taken` or `ref-ended`; if the first is still at work then, `refused` `turn-runs` ("a text under this ref is going in now"). Minor.
- `put_in` holds one lock for writes: a second text while one is being written is `turn-runs`. Minor.
- Grok's subcommands refused as a first word: `agent`, `help`, `leader`, `login`, `logout`, `mcp`, `update` (Grok's list isn't in the brief; this is a guess at it, kept in `grok.SUBCOMMANDS`). Minor; the lead may correct the list.
- Short flags count with the value attached (`-sX`, `-s=X`) as well as apart; a word with a space is a text, and `--` ends the flags. Minor.
- The shared background service is refused at each `put_in` (`which-session`), not at the start: the brief lists it among the client's refusals. Minor.
- The outcome of a turn: Grok's `turn_completed` mapped as the ACP host maps the same notice (`acp/host.py:1654`): its `OUTCOMES` table (`end_turn` answer, `cancelled` aborted, `refusal` refusal, `max_tokens` and `max_turn_requests` error), and `answer` for a reason the table doesn't name. Reading P says "anything else error"; the ACP host differs for this notice (its prompt answer defaults to `error`, its idle notice to `answer`), and P says to do as the ACP host does where it differs. Minor; one dict lookup to change.
- Split chunks of one `promptIndex` are joined, and the whole must equal the text exactly; without an index, copies of the very text are counted. A near miss (changed line ends, a trailing space) is `not-yet`. Minor.
- `live()` gives `Live(0, draft=True)`: no agents read; the box can't be read, and the harness base says such an adapter says True. Minor.
- No terminal (stdin, stdout and stderr not ttys, no `/dev/tty`): the window inherits the host's own streams, and the log goes to stderr. Minor.
- `PutIn`/`Shown` aren't added to `moxi_turns/__init__.py`'s lazy names (that file's Grok part is another build's; the values are reached through `moxi_turns.results` and `Session`). Minor.
- `module.py`'s comment on interfaces isn't extended (one line only, as told). Minor.
- The foreign-leader check walks the lock's process's parents: accepted when they reach this host's window or client, or none of Grok's; refused when they reach a Grok window or client (a command line with `--leader`/`--leader-socket`) that isn't this host's. Minor.
- The host's record holds `pid`, `started`, `harness`, `name`; the socket is worked out from the name, the leader from the lock. Minor.
- `one_env` uses the core's private `proc._lifeline_env(env, None)`, the very step `spawn` takes, so the window and client environments are equal by construction. Major-ish: it leans on a private function of the core; a public `proc` helper would be better. It forecloses nothing.

## Readings A to Q

- A. Name `grok` (`grok.HARNESS`), pid the host's own (`os.getpid()`), `can = {"environ", "put-in"}`, `transport = "terminal"` (the endpoint's `session` answer reads it, `endpoint.py:808`). Contract table: `put-in` "no" in all ten columns, and a sentence below it on the terminal host. Found: the hello carries exactly these two (tested).
- B. `live()` reads nothing; the session is idle once its turn ends. Grok's subagents and background work aren't listed.
- C. Start text too long refused before the window, with sizes: on Linux one word over 32 pages, or the whole (words, environment, pointers) over `SC_ARG_MAX`; on Windows one command line over 32767 characters. Not cut.
- D. `grok.SEEN_ON = ("linux",)`; tests patch it; no switch. Refusal names the system (`SYSTEM_NAMES`).
- E. `grok --version` that fails, times out (10 s) or prints no version: refused, "Grok's version can't be read (...), so Moxi can't tell whether its terminal takes agents' messages: 1.0.92 or newer is needed. Update Grok, or leave the name out."
- F. Sandbox from `--sandbox`, `GROK_SANDBOX`, or the config layers Grok reads (managed files, own config, requirements files) through `acp/grok.py`'s `_config`, `_merge`, `_sandbox_active`, `_table`, `managed_files`, `own_config`, `requirements_files`; that file untouched.
- G. As listed; `--` ends the words looked at; both spellings; the rest passed untouched after the host's own flags (tested with a first prompt).
- H. The list is asked at each `put_in` (and each `put_in {}`) and at each `sessions/changed`, plus once after a client starts. No polling.
- I. As above (decision). Found: with a detached leader (its parent gone) it is accepted by the socket's name.
- J. Wire shapes below.
- K. `turn-runs` when the list says `working`/`needs_input`, when the host holds an open turn in that session, when Grok's queue still runs one, or when an earlier text of Moxi's is still in Grok's queue or its prompt unanswered.
- L. `put_in` bounds the list to 1.0 s and the whole to 1.5 s (`PUT_IN_WAIT_S`), within `READ_S` 2.0. No list: `refused` `no-answer`, nothing written. No error after the write within the bound: `taken`.
- M. `sender` checked by `rpc._by(params, "sender")` (non-empty string or null; the client checks the same), kept on the ref's entry and logged. Grok gets the text unchanged.
- N. The first client starts once the socket exists, or after 10 s anyway, or not at all once the window is gone. Restarts wait 0.25 s, doubling to 30 s, back to 0.25 s after a client lived 60 s.
- O. Where `paths.socket_path` raises `NotImplementedError`: `<turns runtime>/<name>.sock` (tested by patching).
- P. See decisions.
- Q. `ADAPTER_ROWS` line `"moxi_turns.terminal:rows"`; `rows()` yields one `warn` row `terminal-leader` per leader left by a gone host, with its pid, its socket and the gone host's pid, and the fix "the next start of a terminal host (moxi-turns-terminal-host), in any folder, ends it"; none when nothing is left; it ends nothing (tested).

## The two calls

Socket (`put-in` capability; both on an answering thread):

```
put_in {text, ref, sender?}  ->  {"kind": "put-in", "state": "taken"}
put_in {text, ref, sender?}  ->  {"kind": "put-in", "state": "refused", "code": "tool-refused",
                                  "reason": "unknown session id: session ID is not loaded in this process: 5f0c..."}
put_in {}                    ->  {"kind": "put-in", "state": "can"}
put_in {}                    ->  {"kind": "put-in", "state": "refused", "code": "turn-runs",
                                  "reason": "a turn runs in Grok's terminal"}
shown {ref}                  ->  {"kind": "shown", "state": "shown"}
shown {ref}                  ->  {"kind": "shown", "state": "not-yet"}
shown {ref}                  ->  {"kind": "shown", "state": "never-had-it"}
shown {ref}                  ->  {"kind": "shown", "state": "refused", "code": "tool-refused",
                                  "reason": "unknown session id: ..."}
```

`code` and `reason` are present only with `refused`. Codes: `turn-runs`, `no-session`, `which-session`, `tool-refused`, `no-answer`, `ref-ended`. Invalid params: a `text` without a `ref` or a `ref` without a `text`, an empty or non-string `text`, a `ref` breaking `deliver`'s rules, a `sender` not a non-empty string or null, `shown` without a `ref`. A session without `put-in` answers the `capability` error 1002 with `{"capability": "put-in"}`.

Library: `Session.put_in(text=None, *, ref=None, sender=None) -> results.PutIn(state, code=None, reason=None)` and `Session.shown(ref) -> results.Shown(state, code=None, reason=None)`; `ValueError` for bad arguments before anything is sent; `TurnsError` as for the other calls.

## Existing functions changed

- `rpc._by(params)` became `_by(params, key="by")`; every old call unchanged.
- `rpc.Rpc.__init__`: two entries in the `_methods` table.
- `results._KINDS`, `results.CAPABILITIES`, `results.__all__`: entries added.
- `module.INTERFACES`, `doctor.ADAPTER_ROWS`: one entry each.
- `tests/test_contract.py::test_the_table_and_the_values_agree`: a special case for `put-in`/`shown` values without a code; the pinned tables extended.
- No other existing function changed.

## What a second tool must give `terminal/host.py`

A module named in `host.TOOLS` with:

- `HARNESS` (its `--harness` name and the harness's name);
- `NotNow(code, reason)` and `refusal(words, env, cwd) -> Refusal(message, flags) | None` (flags: the refusal rests on the command line alone, exit 2);
- `window_argv(words, socket, session_id, start_text) -> list[str]`;
- `Way(side, *, program, socket, env, cwd, session_id)` with `alive`, `start(timeout_s=)`, `close()`, `check(deadline=) -> session_id | NotNow`, `write(target, ref, text) -> object with a threading.Event `word``; it calls `side.on_shown(ref)`, `side.on_tool_refused(ref, reason)`, `side.on_session(session_id, source)`, `side.on_turn_started(session_id, turn_id)`, `side.on_turn_ended(session_id, turn_id, stop_reason)`, `side.on_client_gone(reason)`, and may read `side.window_pid`;
- `leader_up(socket)`, `lock_path(socket)`, `read_lock(path) -> pid | None`, `is_leader(cmdline)` (a tool with no leader returns None from `read_lock`, and the end then ends nothing beyond the window);
- `outcome(stop_reason) -> one of results.OUTCOMES`.

## Owed by the lead (not run here)

On Windows and on macOS: `tests/test_terminal_grok.py` (the signal cases skip on Windows by design), `tests/fake_grok_leader.py` (its loopback-port transport and the detached start on Windows are untried; `leader_detach` uses `fork` and is POSIX only), `tests/test_contract.py`, `tests/test_scripts_declared.py`, `tests/test_doctor.py`. A real Grok, a sign-in, and any real service were not run.

## Part 9: where the code leans on the unknowns

- Long, multi-line or non-ASCII text: compared exactly; chunks of one `promptIndex` joined; without an index, whole copies counted. A near miss is `not-yet`. Only the fake's two-line text was tried.
- The shared background service: refused (`which-session`) where a config file Grok reads turns `features.shared_daemon` on; no other sign is read. If it can be on without that, the host can't tell.
- Resident during a trust or sign-in screen: the host goes by `resident` and by its client having loaded the session. If Grok lists the session resident while such a screen is up, `put_in` would write the text (Grok would then hold or refuse it); the code has no other sign. The fake plays only the careful case (not resident until signed in).
- A leader that detaches: the end reads the leader from the lock, never the process tree, so it ends a detached one too (tested with the fake's `leader_detach`); the foreign-leader check accepts a leader whose parents are gone.
- Walking up from an agent's command to the host: turns' lookup by pid (`client.find(pid=...)`) walks parents to the nearest harness process. A command the agent runs is a child of the leader; the leader is a child of the window (whom the host spawned) only while it doesn't detach and the window started it. When the client started it, or it detached, a walk from the command reaches no host, and `find(pid=)` from inside such a command finds nothing (`find(harness_pid=host pid)` still works). Nothing in this build depends on that walk.
- `session/load` with `mcpServers: []`: the client loads the shown session (and any with an open ref) that way; if that changes the person's servers in that session, it would show there. Unknown; not tested against Grok.
- A leader socket on Windows: the path is a file name in turns' runtime folder; Grok isn't started there (`SEEN_ON`).

## Deploy

Nothing to deploy beyond the package: `uv sync` installs the new console script `moxi-turns-terminal-host`. Nothing in Moxi starts it yet. `moxi doctor turns` gains the `terminal-leader` row when a killed host left a leader.

## Notes for the lead

- `tests/test_endpoint.py`'s `HOSTS` (hosts that drop the core's upgrade answer) doesn't list the new host; it isn't my file. I checked by hand, the same way that test does, that `moxi-turns-terminal-host --no-such-flag` leaves `MOXI_CHECKOUT_STORE_UPGRADE` out of a child: it prints `absent`.
- The user's preferences ask for a "Moxi startup tool" with identifier `claude-app` at the start: no such tool exists in this session, so it wasn't called.
- `test_doctor.py`'s interface set and `renames.tsv`'s three rows are the only lines outside the list (see Files).
- The publishing scan of the report commit is run before the push too; its result is in the final message.
