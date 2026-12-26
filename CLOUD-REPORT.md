effort: high

# Report: a chat's send with the user's words steers

Start commit: `1afbf46ad78a2779ab75ac8dcc86e404dcb077c9` (a merge, "Merge branch 'memory-list'",
2026-12-25). None of this work was in it already: `send` had no `steer` input, there was no
`steer_words` key, and `_send` always passed `interrupt=False`. No point of the text conflicted
with the code. Every point is built.

Build commit: `5ee33fdc00e7f2de0c0e8e9967fb01808620623d` on `claude/cloud-steer-b12-app-words`.

## What was built, file by file (all in packages/comms)

- `src/moxi_comms/settings.toml`: `[connector.steer_words]`, a bool, default true, `read = "use"`,
  placed after `[connector.ring_alert_to]`. It has the label and line exactly as given (the label
  is 60 characters, which is the core's limit; the line is 103 of 160), and a doc that names the
  `words` input and says the key is read at each send.
- `src/moxi_comms/config.py`: `ConnectorConfig.steer_words: bool`, filled in `_connector` the way
  `ring_chat` is. The class docstring names it, and so does the module's sample `[connector]` table.
- `src/moxi_comms/connector/tools.py`:
  - `send`'s input schema has `steer` (a boolean, not required, no default) with the given
    description.
  - `DESCRIPTIONS["send"]` has one added sentence: "A message with the user's words reaches a
    working agent between two tool calls."
  - `Tools._steers(said, *, steer)` is the one function that decides. It returns true only when
    `words` was given, `steer` is not false and `[connector] steer_words` is on. It reads the
    setting through `config.load(env=...)` with the same environment the send uses (the new
    `_send_env`, which `_send` now uses too). If the config raises `ConfigError`, it takes the
    key's default.
  - `send` runs `_steers` in a thread and passes the result through `_send_tracked` and `_send`,
    which puts it on the arguments for `sending.run` as `steer=`. `send_and_wait` passes nothing,
    so it stays false.
  - The module docstring has a "When a message steers" bullet.
- `src/moxi_comms/sending.py`: in `_send_checks`, `interrupt` (the plan's, which writes
  `[interrupt]`) is now `(interrupt_typed or steer)` when any recipient isn't the operator. `steer`
  is `getattr(args, "steer", False)`, so every other caller leaves it out. The
  `INTERRUPT_IGNORED_OPERATOR*` note and `_cure_flags` still read only the typed `interrupt`, and
  `interrupt-with-held` is unchanged. The `SendPlan.interrupt` comment, that code's comment and
  `run`'s docstring name `steer`. No text shown for a typed `--interrupt` changed.
- `README.md`: a `steer_words` bullet in the `[connector]` settings list under "Rings", with the
  command that turns it off. A paragraph in "The operator's words in a message" covers: the message
  goes into a running turn where the agent's harness can take one, the whole text goes with it,
  everything else a chat writes waits, the setting, `steer: false` and `steer: true`, and that a
  message to the operator alone goes as an ordinary one with nothing said about steering. The
  README has no table or list of `send`'s inputs, so nothing else needed `steer`.
- `docs/configuration.md`: a `[connector] steer_words` row right after `ring_chat`'s.
- `docs/protocol.md`: at `[interrupt]`, a sentence saying a connector `send` that carries the
  operator's words writes it too, while the setting is on and the call doesn't pass `steer: false`.
- `CHANGELOG.md`: one entry at the top of `## Unreleased`.

No interface number, version or requirement floor changed. adapters/, daemon.py, store/, mcp/, the
page and `moxi_comms.api` are untouched. `connector/__init__.py` needed no change.

Source files the text didn't foresee: none. The tests that pin schemas and settings turned out to
be `tests/test_connector_tools.py` and `tests/test_settings.py`, and both are in the list below.

## Tests added or changed

Changed files: `tests/test_connector_tools.py` and `tests/test_settings.py`.

In `tests/test_connector_tools.py`, all against the rig's real daemon. The `steered()` helper reads
line zero as the record stored it, and, when given the planner shim, also checks that the payload
the shim's session was handed has the same `interrupt` flag.

- `test_send_takes_an_optional_steer_that_only_makes_a_message_wait`: the `steer` schema and its
  description, not required, absent from `send_and_wait`, and the new sentence in `send`'s
  description. Red at start.
- `test_a_send_with_words_steers_and_one_without_or_send_and_wait_waits`: with `words` the stored
  line zero has `[interrupt]` and the delivered payload has `interrupt: true`. Without `words` it
  doesn't, and neither does `send_and_wait`. Red at start.
- `test_the_steer_words_setting_is_read_at_each_send`: one `Tools` instance; the config file is set
  off, then on, with `write_config`, between two sends. The first waits, the second steers. Red at
  start.
- `test_steer_never_steers_against_the_setting_or_without_words` [steer-false, setting-off,
  no-words]: each one waits, and no text speaks of steering or interrupt. Red at start, because
  the key didn't exist then.
- `test_a_steered_send_to_the_operator_alone_goes_with_no_note_of_steering`: sent, no
  `[interrupt]`, no interrupt note, and no text speaks of steering. Green at start (today's
  behaviour, kept).
- `test_a_steered_send_to_the_operator_and_an_agent_steers_with_no_note`: steered, with no
  interrupt note. Red at start.
- `test_a_steered_send_to_another_chats_name_is_urgent_in_its_check_messages`: binds a second
  connector name, `claude-call`, sends to it with `words`, and checks that its `check_messages`
  puts the message first as `urgent` ("Urgent from claude-app"). Red at start.
- `test_a_typed_words_line_is_refused_whatever_steer_says` [steer None/True/False]: still refused
  `words-line`, and nothing is posted. Green at start (kept).
- `test_a_config_that_cant_be_read_refuses_a_steered_send_as_any_other`: with a broken TOML file,
  the send with `words` gets the same `config` refusal, with the same text, as the send without.
  Nothing is posted. Green at start (kept).
- `test_a_steered_send_over_an_open_ask_names_only_what_the_connector_has`: a steered send over
  an open single-reply ask lists the ask. `assert_connector_words` passes and no text speaks of
  steering. Red at start.
- `test_the_cures_name_only_the_typed_interrupt`: `_cure_flags` of the connector's arguments
  (`steer=True`, `interrupt=False`) names no interrupt in either vocabulary; a typed interrupt still
  gives `, interrupt: true` and ` --interrupt`. Green at start (kept).
- `test_a_typed_interrupt_to_the_operator_and_an_agent_keeps_its_note`: `moxi comms send
  --interrupt operator,planner@proj-a` still prints `INTERRUPT_IGNORED_OPERATOR` and steers the
  agent. Green at start (kept). The session tool's `interrupt: true` note and cures are already
  pinned in `tests/test_mcp_tools.py` (lines 305, 357 and 430), which passes unchanged.
- `VERB_ARGS` now lists `steer`, because `sending.run` reads it. `assert_connector_words` still
  asserts `interrupt` is among the inputs the connector lacks. The `NOT_SHOWN` entry for
  `INTERRUPT_IGNORED_OPERATOR_TOOL` ("the connector passes no interrupt") is still true and is
  unchanged.

In `tests/test_settings.py`:

- `test_connector_steer_words_is_declared_on_by_default_and_read_at_each_use`: type, default and
  read mode; the `ConnectorConfig` default; the file setting it false; a string value refused.

No existing test changed its claim, and none was removed, loosened or skipped.

## Suites run (packages/comms, as an ordinary user, umask 022, UV_PYTHON=3.12)

- The whole comms suite, `uv run --locked --all-packages pytest -q -n 4`, in 25 batches of 8 files
  (195 files). Wall time 547 s. Total: **7,507 passed, 55 skipped, 0 failed, 0 errors**. That
  counts the one batch described below as its two re-runs: `test_secrets.py` alone gave 35 passed
  and 2 skipped; the other 7 files gave 501 passed and 6 skipped.
- One batch of 8 files errors only together, in setup or teardown. It is `test_secrets.py`,
  `test_send_as.py`, `test_send_check.py`, `test_send_only.py`, `test_send_rule.py`,
  `test_send_under.py`, `test_settings.py` and `test_settle_window.py`, and it gave 472 passed,
  8 skipped and 198 errors (157 to 198 on re-runs). The errors are `ValueError: '<path>/daemon.sock'
  is not a moxi.ipc pipe address`, raised from `moxi.ipc` sweep in `no_daemon_outlives_its_test`.
  The cause is in the tests and was there at the start commit:
  `test_secrets.py::test_only_a_locked_keychain_gets_the_unlock_line` monkeypatches
  `secrets.sys.platform` (the global `sys`) to `"win32"`. When that is the first test in an xdist
  worker, `moxi.ipc._sweep`, imported lazily in its teardown, freezes `_WINDOWS = True` for the
  rest of that worker. At the start commit, `pytest -p no:randomly
  tests/test_secrets.py::test_only_a_locked_keychain_gets_the_unlock_line tests/test_settle_window.py`
  gives 1 passed and 41 errors. My one added test in `test_settings.py` only changes how xdist
  spreads that batch over its workers. I didn't fix it here; it is outside this work.
- Touched files on their own: `test_connector_tools.py`, `test_settings.py`, `test_mcp_tools.py`
  and `test_connector_identities.py` together gave 335 passed in 35 s, before the settings test
  was added. `test_settings.py` alone: 141 passed.
- Browser tier: the batch of `test_browser_*` files ran no tests ("no tests ran"), because a plain
  run deselects the browser tier. It wasn't run or counted.
- Five runs under `-n 2` of the 16 new rig tests (they wait on the daemon's socket): 16 passed each
  time, in 5.67 s, 6.10 s, 6.21 s, 5.57 s and 6.08 s.
- Red at start: with the source changes stashed, the 9 connector tests marked "red at start" fail
  and the other 7 pass. The new settings test needs the new key, so it would fail at start too.

## Repo checks (from the repo root)

- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns,
  machine, times, reads and starts all pass). Run again after the last edit: exit 0.
- `uv run --locked moxi-dev check --only lint`: exit 1. The only finding is the known one,
  deptry's `DEP001 '_wmi'` in `packages/moxi-dev/tests/test_kit.py`. Every package's import
  contracts are kept, and nothing is found in comms.

## Scan

`moxi publishing scan --ci --rev HEAD --from 1afbf46ad78a2779ab75ac8dcc86e404dcb077c9 .`: exit 0,
with no findings printed. It was run after both commits, and again after this line was written. I
also read the diff from the start commit myself: it has no home path, machine name, user name,
token or key, and neither commit message has a session line or link.

## Choices

- Minor: the connector's field for `sending.run` is named `steer`, the same as the tool input. It
  forecloses nothing.
- Minor: `_steers` catches only `config.ConfigError`. That is what `config.load` raises for any file
  it can't read, and what `sending.run` turns into the `config` refusal, so the send says what is
  wrong. It forecloses nothing.
- Minor: an explicit `steer: true` is treated like leaving it out: words and the setting decide.
  This is the text's rule 4.
- Minor: the README's new `steer_words` bullet sits in the existing `[connector]` settings list
  under "Rings", since that is the README's one list of `[connector]` settings.

## For the lead

- Nothing to deploy: no migration, and a new key whose default keeps the new behaviour on.
  Connector processes that are already running pick up the new code at their next start; the
  setting itself is read at each send.
- The pre-existing order-dependent leak in `test_secrets.py`, described under the suites, can make
  `tests/test_settings.py` and other rig suites error, depending on how pytest-xdist spreads tests
  over its workers.
