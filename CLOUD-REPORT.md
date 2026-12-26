effort: high

# Report: adapters tell who may steer; a send that asks to steer is told

Start commit: `14161303d8e6ed17fb0333ad87c1dcaacc59b836`.
Build commit: `3d82fb9726b93171d94920afab0d3c59251991b8` on `claude/cloud-steer-b2-senders-told`.
Only `packages/comms` changed. Interface 13 → 14.

## Built, file by file

Source (`packages/comms/src/moxi_comms`):

- `client.py`: `bind(..., steering=None, takes_steer=None)` sends each only when given;
  `steering(steered_by, lead, directors, policy_directors)` builds the bind's object;
  `REPORT_FIELDS` gains `takes_steer`.
- `adapters/claude_shim.py`: the shim's bind carries `steering` and, once the session is
  found, `takes_steer` (on bind, activity and turn-ended fields, beside `endpoint`);
  `notify_endpoint(present, takes_steer)` stores it.
- `adapters/claude_adapter.py`: `takes_steer()` (false for a headless session, else
  whether turns offers steer, None before a session or when unreadable); `_can_steer`
  reads the same source.
- `adapters/headless.py`: `reads_steer_at_next_turn(headless=)`, the one source the
  launch printout's `read at the next turn` and the told `takes_steer` share.
  (Unforeseen: needed so the printout and the bind can't disagree.)
- `adapters/session.py`: `steering_line` reads that source. (Unforeseen, same reason.)
- `adapters/hosted.py`: `takes_steer()`; `session_report` adds it once found.
- `adapters/harness.py`: `steering()`; `connect_daemon` binds with it.
- `adapters/terminal_session.py`: binds with `steering`; `takes_steer()` is False from
  the first bind.
- `daemon.py`: `Binding.steering` / `Binding.takes_steer` (memory only); `_steering_told`
  validates the shape (bad shape or unknown `steered_by` → not told, one log line, bind
  never refused; unknown extra keys passed over); `takes_steer` taken only as a bool and
  only from the binding's own connection; `session` reads `steer` and answers `steers` /
  `steers_not` in the brief's order (`_steers`, `_steer_author`); `agents` rows add
  `steered_by`, `lead`, `takes_steer`, `steering_told`.
- `attribution.py`: `identity_tier()` split out of `from_record` and used by both.
- `directors.py`: module text only (the bind now carries the setting).
- `cache.py`: `Target.steers` / `steers_not`; `session_target(..., steer=)`.
- `words_rights.py`: `connector_words_count()` (the words-count test the sender uses).
- `sending.py`: the wish is worked out before the daemon is asked; `STEER_NOTES`,
  `STEER_EXPIRES`; `_steer_question`, `_steer_notes`, `_harness_named` (via
  `moxi.harnesses.display_name`); `SendPlan.steers` / `steer_notes`; `Recipient.steers`.
- `mcp/tools.py`: send description; `steers` per recipient, non-required in the schema,
  omitted when None.
- `connector/tools.py`: `steers` per recipient on `send` (only when it asked to steer).
- `cli.py`: `--interrupt` help sentence; module text paragraph on `--interrupt`.
- `roster_view.py`: `, steered by <value>`; `--seats` `(lead)`; `interrupt delivers at
  idle` for every binding that told `takes_steer` false (the OpenCode kind constant is
  gone).
- `api/__init__.py`: interface 14; `Agent` and `RosterRow` gain `steered_by`, `lead`,
  `takes_steer` (default None).
- `module.py`: `INTERFACES` gains 14.

Texts: `docs/protocol.md` (the setting paragraph, `--seats`, `bind`/`activity`,
`session`'s `steer`, `agents`, older side), `docs/adapters.md`, `docs/security.md`,
`README.md` (who may steer, `--interrupt`, the connector's `send`, `moxi comms agents`),
`CHANGELOG.md` (one bullet at the top of `## Unreleased`).

## Tests

New file `tests/test_steer_told.py`, 57 tests:

- adapters tell: shim bind carries setting and `takes_steer` once found; a launch with no
  setting tells it too; hosted Codex/OpenCode/Pi/ACP tell the setting before found and
  `takes_steer` after; Claude adapter tells after found, not before; headless Claude says
  false; terminal says false at first bind; after a daemon restart each bind tells both
  again; the connector's binding tells neither.
- daemon: bad `steering` shapes count as not told with one log line and the bind works;
  unknown keys passed over; `takes_steer` only as a bool; a connection that doesn't hold
  the binding changes nothing; the answer in its order; endpoint gone → null; a read
  without `steer` answers as before; the answer changes nothing.
- agreement: for 10 senders × 5 launches, the daemon's `steers` matches what the adapter
  does (`lower_barred_interrupts`) and an expected table.
- sender: running-turn end-to-end (NOTE and the message waits; the lead gets no NOTE and
  steers); the OpenCode name in the harness NOTE; four recipients → three NOTEs in line
  zero's order; `--check` and `reply` say the same; a sender-set expiry is appended, never
  and the config default are not; a send that didn't ask prints and asks as before; none
  for the operator, an unbound name, a session not found, a cold cache; `api` `steers`
  true/false/None.
- surfaces: mcp tools NOTEs and `steers` match their schemas (send and reply); the send
  description; connector `send` (harness NOTE only where words count; words that don't
  count → three; words test can't be made → harness only; no words / switch off /
  `steer: false` → none; `send_and_wait` never asks; the connector's own name none).
- old/new: older daemon with new adapter and sender; older adapter with new daemon; an
  older answer without `steers`, and odd values.
- roster: `agents` row, `--seats` lead, start text and mcp agents; a declared director
  names no lead; raw rows, `--json`, `api.roster`, `RosterRow` defaults.
- ACP without start text: a lead's mail is information.

Existing tests whose claim changed:

- `test_api.py`: interface 14 offered and loadable, 15 refused; `Agent`, `RosterRow` and
  `Recipient` field lists gain the new fields.
- `test_release.py`: `INTERFACES` includes 14.
- `test_roster_messageable.py`: the `--seats` idle words are said for a binding that told
  `takes_steer` false, not for the OpenCode kind (renamed
  `test_seats_says_a_name_whose_session_takes_no_steer_takes_interrupt_mail_at_idle`).
- `test_roster_rows.py`: `agents --json` rows carry `steered_by`, `lead`, `takes_steer`.
- `test_steered_adapters.py`: the "judged once" counter counts the adapter's calls only;
  the daemon now asks `may_steer` too.
- `test_cache_clock.py::test_a_new_thread_after_no_record`: the found session's report
  also carries `takes_steer`.
- `test_page.py::test_a_row_is_the_reads_fields_and_no_shape_carries_a_path_or_a_token`:
  the page row is `RosterRow`'s fields except the three steer fields (the page is
  unchanged).
- `test_asks.py::test_the_served_tools_teach_with_a_provider_within_the_bound`: the tool
  listing's bound rises from 7800 to 7900 characters (the `steers` schema entry on send
  and reply, and the reworded sentence).

## Suites run

- Whole `packages/comms` suite, 18 parts of 12 files, `-n 4`: 8134 passed, 4 failed, 75
  skipped, 593 s summed. The 4 failures were the last three tests above, fixed; their
  three parts re-run: 422 + 498 + 517 passed, 4 skipped, 0 failed. Total after fixes: 8138
  passed, 75 skipped, 0 failed.
- `tests/test_steer_told.py` five times under `-n 2`: 57 passed each time, 10.59 s, 10.85 s,
  10.76 s, 10.35 s, 10.74 s.
- `uv run --locked moxi-dev check --static` on the build commit: exit 0.
- `uv run --locked moxi-dev check --only lint`: exit 1 only for the known sandbox finding
  `packages/moxi-dev/tests/test_kit.py: DEP001 '_wmi'`; comms passes. (A first run flagged
  `jsonschema` in the new test as a transitive dependency; the test now checks the schema
  without it.)

## Scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from
14161303d8e6ed17fb0333ad87c1dcaacc59b836 .` from the repo root: exit 0, no output, on the
build commit and again with this report committed. The build diff was read for home
paths, machine and user names, tokens and keys: none.

## Open decisions

- Minor: `agents`' `lead` is the lead where it counts (`directors.lead_beside`), null when
  the launch declared a director. Forecloses nothing.
- Minor: `steering` is taken from `bind` only, not from `activity`. Forecloses nothing.
- Minor: a `steering` object must have all four keys to count as told.
- Minor: a granted helper session isn't part of the `steer` question, so the daemon's
  answer reads it as not a helper; the adapter still lets it in. Could add a field later.
- Minor: an unbound name's `session` answer with `steer` gives `steers: null`.
- Minor: `page.py`'s comment that the page row is `RosterRow`'s fields is left as is,
  since the page is unchanged.

## Deploy

Upgrade comms; restart the daemon and the adapters' sessions to tell their settings.
Nothing to migrate: the setting lives in memory on each binding.

## Notes for the lead

A daemon or an adapter from before this change tells nothing, and the sender then says
nothing; mixed versions are safe.
