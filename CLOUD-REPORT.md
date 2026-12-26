effort: high

# Who may steer: `moxi comms acp`, `moxi comms terminal` and the rosters

Start commit: `7917f8d0c5d9c477fab8d39115ae8f22e058adee` (Merge branch
'listed-fixes-lander-idle'). Branch `claude/cloud-steer-b7-acp-rosters`.

Nothing in the text contradicted the code or could not be built. The start commit already
had the rule, the stamps, the flags on the four other wrappers, `lead_for`,
`add_steering_flags`, `respawn.session_of`'s stamp reads and the `CodexAgent` /
`OpenCodeAgent` fields; none of it was built again.

## What was built, file by file (packages/comms)

- `src/moxi_comms/adapters/acp_wrapper.py`: both parsers take `add_steering_flags`;
  `plan` asks `lead_for` (with the launch's own directors and the policy part) inside its
  refusal block, so a bad lead is `Refused` with exit 2 before anything starts; the values
  go to `AcpAgent`. New `acp_steers(harness)`: reads `moxi_turns.acp_profile(harness)`,
  True where `steer` or `steer_prompt` is set, None for no profile or a turns whose
  profiles have neither field. `print_plan` passes `plan_head` the answer: False for the
  terminal host, else `acp_steers`. `adapter_spec` drops `steered_by` and `lead` when
  None, so the recorded spec in `tests/fixtures/acp_compose.json` is unchanged;
  `agent_of_spec` reads a spec without them. Module text: both usage blocks and a
  paragraph. `--steered-by`/`--lead` stay out of `ACP_WRAPPER_FLAGS` and out of the host
  line; on `terminal` `terminal_args` already splits at the first `--`.
- `src/moxi_comms/adapters/acp.py`: `AcpAgent.steered_by` and `lead` (None by default),
  stamped by `env`. hosted.py unchanged: its `flush_interrupt` now finds both fields.
- `src/moxi_comms/adapters/session.py`: `steering_line` takes the answer from its caller
  (`steers: bool | None`) instead of asking `adapter_capabilities` itself; new
  `harness_steers(harness)` holds that ask for the wrappers of a harness's own host.
  `main` passes `harness_steers("claude")`, only when the launch set a value.
- `src/moxi_comms/adapters/harness.py`: `plan_head(..., steers=None)` takes a callable,
  asked only when the agent has a value (replaces the `harness=` keyword).
- `src/moxi_comms/adapters/codex_wrapper.py`, `opencode_wrapper.py`: `plan_head` gets
  `steers=lambda: harness_steers(<harness>)`; the roster branch sets
  `agent.lead = roster_rows.row_lead(agent)` for the one row launched.
- `src/moxi_comms/adapters/roster_rows.py`: `parse_steered_by(where, section)` beside
  `parse_takes_policy` (absent: None; anything but the three words: `ConfigError` naming
  file, row, value and the three words); `row_lead(agent)` calls `session.lead_for` with
  the row's directors and policy part (`launch_declared` decides inside `lead_for`).
- `src/moxi_comms/adapters/codex_roster.py`, `opencode_roster.py`: `steered_by` in
  `_ENTRY_KEYS` (not in `_DEFAULT_KEYS`, so the defaults tables refuse it with their
  "name(s) one identity's own" refusal); rows parse it; module texts list the key and
  describe it.
- `src/moxi_comms/constants.py`, `src/moxi_comms/api/__init__.py`: `STEERED_BY_WRAPPERS`
  gains `acp` and `terminal`; both texts say it names wrappers (the word after
  `moxi comms`), not harnesses. Interface number unchanged.
- `README.md`, `docs/adapters.md`, `docs/configuration.md`, `CHANGELOG.md` (new bullet at
  the top of Unreleased, per CONTRIBUTING's rule against changing lines one didn't add).

Source file the text didn't foresee: `src/moxi_comms/adapters/pi_wrapper.py` (one call:
`steering_line` now takes the caller's answer, so Pi's wrapper passes
`harness_steers("pi")`). `session.py` was also touched for the same reason.

## Tests

Added:
- `tests/test_steered_acp.py` (72 cases): both values reach agent, env and no host word
  (acp, terminal, bare/scoped/`@global` lead); a bad lead exits 2 with nothing started; a
  bad value is argparse's invalid choice; after `--` they are the tool's words and set
  nothing; before it they set both and the tool's words stay whole; `--resume` keeps its
  own line's values; typed in an agent's shell that agent leads, from a person's terminal
  nobody, an unanswered claim gives no lead; `--lead ""`, a lead, a declared director and
  no flags ask nobody; only machine-wide directors ask once, before `_run`; a declared
  director drops the lead, a machine-wide one steers beside it; the Windows spec carries
  both and an older spec reads; the printout per value for an ACP profile with `steer`,
  one without, and the terminal, right after the directors line; `claude` and `codex` on
  ACP print what their profile says although their own adapter offers `steer`; a turns
  whose profiles lack both fields adds nothing; neither flag: no stamp, no line, no ask,
  no profile read. Through `plan` to a real `AcpAdapter` with a running turn: under
  `director` the lead steers and another agent waits and arrives once, the operator, the
  agent's own helper and the Claude app with the operator's words steer; `nobody` keeps
  the lead out; `anyone` lets another agent in and a sender comms can't verify waits (no
  setting: it steers); a session without `steer` takes all at the turn's end; the
  replacement `respawn.session_of` builds from an ACP launch's stamps keeps both.
  Terminal: a message sent with `--interrupt` goes in as any other under `nobody` and
  `director`, with both stamps and the line.
- `tests/test_steered_rosters.py` (48 cases): each value on a Codex and an OpenCode row
  reaches agent, env and printout; a row without the key stamps, prints and asks nothing;
  a roster launch still refuses both flags; a row with its own director asks no lead; a
  row with only the machine-wide director asks once and both steer; `load` and
  `config.check_text` ask nobody; six bad values refused by the config check and by a
  launch (file, row, value, three words); the key in both defaults tables refused;
  another row's bad value starts nothing while a send still goes; a Codex row's rule in a
  running turn (`director`, `nobody`, `anyone`).

Changed (claim changed only where this work makes it untrue):
- `tests/test_steered_launch.py`: `test_the_sign_names_the_wrappers_that_take_the_flags`
  now expects the six names; `test_acp_and_terminal_know_neither` became
  `test_acp_and_terminal_take_both` (its claim is reversed by this work).
- `tests/test_may_steer.py::test_the_api_says_which_wrappers_take_the_flags`: six names.
- `tests/test_acp_comms.py`: `NOT_HANDED_ON` gains `--lead` and `--steered-by`.
- `tests/test_opencode_wrapper.py`: `ROW_KEYS` gains `steered_by: identity`.

Red at the start commit: 120 of the new cases fail there (source stashed); those that
pass there are the unchanged-behaviour guards (no key, the roster refusal of the flags,
no setting with an unverified sender).

## Runs

- packages/comms whole default suite, 27 parts of 8 files each, `-n 4`: 7888 passed,
  55 skipped, 0 failed, 573 s wall. The default `addopts` deselect browser tests; run
  separately with `-m browser` and a symlinked Chromium folder: 123 passed, 237 s.
- Five runs of `tests/test_steered_acp.py tests/test_steered_rosters.py` under `-n 2`:
  120 passed each time (6.25 s, 6.28 s, 6.01 s, 6.19 s, 6.02 s).
- `moxi-dev check --static`: exit 0 (refs, names, ruff, pronouns, machine, times, starts
  pass). `moxi-dev check --only lint`: comms passes; the one failure is the known deptry
  `_wmi` finding in packages/moxi-dev/tests/test_kit.py, not touched here.

## Choices

- `steering_line` now takes the caller's answer (minor): its first parameter `harness`
  is gone and `harness_steers` holds the old ask; `plan_head`'s `harness=` became
  `steers=` (a callable, so nothing is asked without a value). Only comms calls them.
- The Windows spec carries `steered_by`/`lead` only when set (minor), so the recorded ACP
  launches stay byte for byte; a spec without them reads as before.
- No ACP adapter replacement was built (none asked). An ACP `claude` session's claim is
  `claude-shim` with the host as its root, which the daemon's respawner can replace;
  `session_of` already reads both stamps, now present. Codex-kind adapters have no
  replacement today.
- The roster refusal text for `--steered-by`/`--lead` on a roster launch was left as is:
  it says the row holds the settings, not that it can't.
- `docs/configuration.md` example uses `/home/you`. The opencode and codex roster module
  texts said `[*.defaults]` holds any row key but one; they now say what the code does
  (sandbox / model alone), since the new key is refused there.

Nothing forecloses later work. No deploy step: no config, setting or store change.

## Scan

`moxi publishing scan --ci --rev HEAD --from 7917f8d0c5d9c477fab8d39115ae8f22e058adee .`
over both commits and the tree: exit 0, no findings printed. My own read of the diff
found no home path but the example `/home/you`, no machine or user name, token or key.
