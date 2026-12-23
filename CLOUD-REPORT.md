# Cloud report: connector, the facilitate reminder's words

effort: high

## Read this first

One thing in today's code stands beside the design badly, and this build changes nothing
for it. While `startup` is served (a provider gives a section, or layered instructions are
on), the registry reads `startup.instructions.enabled` from the config file at every tool
listing and call (`Registry.serves_startup`, `Startup.tool`, both through
`settings.instructions_enabled`, which calls `settings.load()`). A config file that breaks
while the connector runs therefore makes every tool call answer a JSON-RPC
`-32603 Internal server error`, so no reply goes out at all, reminder or not. The
reminder's own reader keeps the last good words as the design says (shown by tests and by
the live check), but a reply carries them through a broken file only while `startup` is
withheld (`tools.withheld = ["startup"]`). The live check's second phase shows the
failure with `startup` served. Routing `instructions_enabled` through the same live reader
would settle it; that touches startup and providers, which this stage leaves alone.

## Start commit

`0819c23ce705d9d32ea3a2c80dcfdb7df2b44107` (on `origin/ci/queue-0819c23ce705-793`). None of
this stage was there before.

## What was built, file by file (packages/connector)

- `src/moxi_connector/facilitate.py`: `REMINDER_KEY` (`facilitate.reminder`) and
  `REMINDER_MAX_CHARS` (800, the one constant). `own_reminder(value)` scrubs with
  `scrub.scrub_text` and gives None for empty, only white space, or not a string;
  `reminder_problem(value)` says why a value is too long; `reminder_text(value)` gives the
  scrubbed words or `REMINDER`. `Reminder(read)` reads the setting at each `text()` call,
  never raises (a failed read keeps the last value read, logged once until a read works
  again), and logs a too-long value once per value. The status row is now a row of parts
  in a fixed order joined by "; " at the worst level of its parts (`_worst`, ranks ok <
  off < warn): part 1 is today's switch text unchanged (`_switch_part`), part 2 the
  reminder while the setting gives words of its own (`_reminder_part`). `status_row` takes
  a new keyword `reminder` (the setting's value). `DESCRIPTION` is the design's text.
  `REMINDER` is unchanged. Module docstring says how the words are read.
- `src/moxi_connector/app.py`: `Host.reminder` (a `facilitate.Reminder`, by default the
  shipped words); `Tools.call_tool` passes `self.host.reminder.text()` to `to_mcp` for a
  reminded reply. Where it goes and which replies carry it are as before; `to_mcp` puts the
  one string in the text and the structured value, both scrubbed. Docstrings updated.
- `src/moxi_connector/settings.py`: `reader(report=)` gives the module's
  `moxi.config.Config`; `check` refuses a `facilitate.reminder` past 800 characters after the
  scrub, so `moxi config set` never writes one. Docstring lists the rule and the read.
- `src/moxi_connector/settings.toml`: the key `facilitate.reminder` (string, default empty,
  `read = "use"`, `label`, `line`; doc names the limit in characters and that it rides twice).
- `src/moxi_connector/daemon.py`: `main` makes the one live reader from the load it already
  did (`settings_reader.start()`, so a file broken at the start refuses the start as
  before), reports a later broken file through the connector's log, and gives the host
  `facilitate.Reminder(lambda: settings_reader.use("facilitate.reminder"))`. Docstring says so.
- `src/moxi_connector/cli.py`: `_facilitate_row` reads the setting here (a config that
  doesn't read gives no second part) and passes it to `status_row`. Docstring names it.
- `README.md`: the settings list; the facilitate section says the shipped words apply
  unless you give your own, then the setting, its 800-character limit after the scrub, one
  text for every sign-in, that it rides twice (800 cost 1,600), refused by `moxi config
  set`, a hand-written long value gives the shipped words with a log line and a status
  warn, empty gives the shipped words, read at each reply with no restart, last good words
  while the file doesn't read; status shows the count.
- `docs/security.md`: the facilitate bullet no longer calls the reminder fixed text: it is
  the shipped text or the setting's words, one text for every sign-in; no connector tool
  writes the setting; it lives in your config file, so whoever can change that file can
  change it, an agent on the machine as well as you; 800 characters after the scrub,
  twice a reply, so at most 1,600; no restart.
- `CHANGELOG.md`: one entry at the top of Unreleased.
- `tests/test_facilitate.py`, `tests/test_settings.py`: below. The existing description
  test now asserts the new `DESCRIPTION`; the label test lists the new key.

No version, interface number, requirement floor or dependency changed. signin.py, oauth.py,
providers.py, codes.py and control.py are untouched.

## Tests added and what each proves

`tests/test_facilitate.py`:
- `test_an_empty_or_white_space_setting_gives_the_shipped_text` (7 cases): "", spaces,
  tabs and newlines, only zero-width characters (empty after the scrub), a control
  character, None, a number: the shipped `REMINDER`; a `Reminder()` with no reader too.
- `test_the_description_is_true_whatever_the_reminder_says`: `DESCRIPTION` is the design's
  text and names none of the shipped wording.
- `test_words_of_ones_own_ride_on_every_reply_of_a_sign_in_that_is_on`: with words of one's
  own, every kind of reply (tool answer, no schema, refusal, provider's own `facilitate`,
  raised tool, unknown tool, invalid arguments, startup, the switch call itself) ends with
  them once in the text and once in the structured value; none carries the shipped words;
  replies validate against the listed output schemas; before the switch is on and after it
  is off nothing rides.
- `test_words_of_ones_own_ride_on_no_reply_of_another_sign_in`: a sign-in that is off
  carries nothing.
- `test_each_providers_listed_schemas_admit_its_values_with_words_of_ones_own` (7
  providers): every listed schema of every installed provider admits a value with words
  of one's own, 800 characters included.
- `test_exactly_the_most_characters_ride_and_one_more_gives_the_shipped_text`: 800 ride; 801
  give the shipped words for five replies with one log line, which holds neither the
  words nor the value.
- `test_a_long_value_is_logged_once_per_value`: one line per distinct too-long value.
- `test_the_reminder_is_counted_and_sent_as_scrubbed`: 800 visible characters plus
  zero-width, bidi, control and soft-hyphen characters pass and are sent scrubbed in both
  places.
- `test_a_read_that_fails_leaves_the_last_words_and_the_reply`: a raising read keeps the
  last words, logged once.
- `test_a_change_of_the_file_reaches_the_next_reply_and_a_broken_file_keeps_the_last`:
  through `settings.reader()` and a running front, a change of the file reaches the next
  reply, a file that breaks keeps the last good words (reported once), white space gives
  the shipped words, a hand-written 801 gives the shipped words with one log line
  (`startup` withheld; see Read this first).
- `test_the_daemon_reads_the_reminder_through_its_one_reader`: `daemon.main` makes exactly
  one reader, and the host's reminder follows the file through it and keeps the last good
  words when it breaks (socket and loop stubbed; nothing listens).
- `test_a_file_broken_at_the_start_refuses_the_daemon`: as before, exit 1.
- `test_with_no_words_of_ones_own_the_row_reads_as_it_did`: unchanged rows.
- `test_words_of_ones_own_are_the_rows_second_part`: off, on, withheld, one character,
  counted after the scrub.
- `test_a_reminder_too_long_warns_and_the_worst_part_sets_the_level`: a long reminder warns
  beside off, on and withheld; an unreadable switch file warns with an ok reminder part.
- `test_the_worst_level_ranks_warn_over_off_over_ok`.
- `test_status_prints_the_reminders_part_from_the_config`: `moxi connector status` and
  `--json` from a real config file: own words, 801 (warn), empty (row as before).

`tests/test_settings.py`:
- `test_the_reminder_setting_is_read_at_use_and_empty_by_default`.
- `test_the_check_takes_800_characters_after_the_scrub_and_refuses_801`: 800 pass, 800 plus
  scrubbed characters pass, 801 refused with the key named.
- `test_a_config_change_writes_800_characters_and_not_801`: `moxi.config.set_value` (what
  `moxi config set` runs) writes 800 and refuses 801, leaving the file as it was. The live
  check runs the real `moxi config set` too.

## Suites run (as an unprivileged user, umask 022, Python 3.12)

- packages/connector, whole default suite: 946 passed, 0 failed, 0 skipped, 24.3 s
  (27.5 s wall).
- packages/connector, `-m "browser or slow or build or live"`: 1 passed (the browser
  sign-in), 3.5 s, with PLAYWRIGHT_BROWSERS_PATH pointing at a folder of symlinks named for
  the build the pinned Playwright wants. Without it the test errors for want of the build.
- `tests/test_facilitate.py tests/test_settings.py` five times under `-n 2`: 91 passed each
  time (4.8 s, 4.3 s, 4.6 s, 4.5 s, 4.5 s). The new tests wait on no clock or socket; the
  file-change ones depend on the config file's stamp changing, and every rewrite changes
  the file's size.
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames, release, pronouns,
  machine, times, reads pass), 462 s.
- `moxi-dev check --only lint`: exit 1 only for the known deptry `_wmi` finding in
  packages/moxi-dev/tests/test_kit.py; connector's lint steps pass.

Failures met while building and fixed: the renames step read new `moxi.config` imports in
the test files as making `.set` and `"set"` the renamed `config.set`; the tests now reach
the reader through `moxi_connector.settings` and call `config.set_value`, and a test
registry starts with `{}` in place of a `HOME` mapping. No failure is left.

## Live check (Linux)

A venv of its own holding only `moxi` and `moxi-connector` (editable from this checkout), a
stand-in provider on PYTHONPATH (a dist-info `moxi-standin` whose entry point
`moxi.connector.providers: standin` gives one `echo` tool with an output schema and an
open mint gate), and a driver script outside the repo. It starts the stage's own
`moxi-connector-server` as a real process with `MOXI_HOME`, `MOXI_CONNECTOR_CONFIG_HOME`,
`MOXI_CONNECTOR_STATE_HOME` and `HOME` under a fresh folder, a spare loopback port and
`public_url = "https://door.example.net"` (requests go to 127.0.0.1 with that Host). It
signs in through the real `/register`, `/authorize` (GET, then the form POST with a code
from the real `moxi connector code`) and `/token`, calls `/mcp` with the access token,
changes the setting with the real `moxi config set`, and stops the server with SIGTERM.
Nothing of the user's running connector is touched. `<live>` stands for the run's folder.

Phase 1 (`tools.withheld = ["startup"]`, see Read this first):

```
moxi-connector-server started, pid 3187, 127.0.0.1:43943
POST /register -> 201
GET /authorize -> 200
$ moxi connector code --label live  -> exit 0 (a code was printed)
POST /authorize -> 303, redirect to https://claude.ai/api/mcp/auth_callback
POST /token -> 200
switch off: text='echo hi'
            structured.facilitate=None
PASS switch off: no reminder
facilitate on: text='Facilitate mode is on.\\n\\nFacilitate mode is on: you are only passing words between the user and the agents. G...s the user asks for them.'
               structured.facilitate=None
shipped: text='echo hi\\n\\nFacilitate mode is on: you are only passing words between the user and the agents. Give the user ea...s the user asks for them.'
         structured.facilitate="Facilitate mode is on: you are only passing words between the user and the agents. Give the user each agent's words as they are, and give the agents the user's words as
PASS shipped words in both places
$ moxi config set connector facilitate.reminder Carry each word as it is, and add none of your own.  -> exit 0
    connector: facilitate.reminder set (by cli)
own words: text='echo hi\\n\\nCarry each word as it is, and add none of your own.'
           structured.facilitate='Carry each word as it is, and add none of your own.'
PASS own words in the text and the structured value, no restart
$ moxi connector status  -> exit 0; row: ['facilitate: on for 1 sign-in: live; the reminder is your own (51 characters)']
$ moxi config set connector facilitate.reminder   -> exit 0
    connector: facilitate.reminder set (by cli)
emptied: text='echo hi\\n\\nFacilitate mode is on: you are only passing words between the user and the agents. Give the user ea...s the user asks for them.'
         structured.facilitate="Facilitate mode is on: you are only passing words between the user and the agents. Give the user each agent's words as they are, and give the agents the user's words as
PASS emptied: shipped words back
$ moxi config set connector facilitate.reminder Pass it on word for word.  -> exit 0
    connector: facilitate.reminder set (by cli)
own words 2: text='echo hi\\n\\nPass it on word for word.'
             structured.facilitate='Pass it on word for word.'
PASS second own words
(appended '[broken' to the config file)
broken file: text='echo hi\\n\\nPass it on word for word.'
             structured.facilitate='Pass it on word for word.'
PASS broken file: last good words stay
broken file again: text='echo hi\\n\\nPass it on word for word.'
                   structured.facilitate='Pass it on word for word.'
PASS broken file, second reply: last good words stay
(wrote facilitate.reminder of 801 characters into the file by hand)
801 by hand #1: text='echo hi\\n\\nFacilitate mode is on: you are only passing words between the user and the agents. Give the user ea...s the user asks for them.'
                structured.facilitate="Facilitate mode is on: you are only passing words between the user and the agents. Give the user each agent's words as they are, and give the agents the user's w
PASS 801 by hand #1: shipped words
801 by hand #2: text='echo hi\\n\\nFacilitate mode is on: you are only passing words between the user and the agents. Give the user ea...s the user asks for them.'
                structured.facilitate="Facilitate mode is on: you are only passing words between the user and the agents. Give the user each agent's words as they are, and give the agents the user's w
PASS 801 by hand #2: shipped words
801 by hand #3: text='echo hi\\n\\nFacilitate mode is on: you are only passing words between the user and the agents. Give the user ea...s the user asks for them.'
                structured.facilitate="Facilitate mode is on: you are only passing words between the user and the agents. Give the user each agent's words as they are, and give the agents the user's w
PASS 801 by hand #3: shipped words
$ moxi connector status  -> exit 0; row: ['warn: facilitate: on for 1 sign-in: live; facilitate.reminder holds 801 characters after the scrub, more than 800, so replies carry the shipped reminder']
$ moxi config set connector facilitate.reminder wwwwwwwwwwwwwwwwwwww...  -> exit 2
    moxi: <live>/connector-config/connector/config.toml: key 'facilitate.reminder': holds 801 characters after the scrub, more than 800; fix: shorten it to 800 characters or fewer, or empty it to use the shipped reminder
PASS moxi config set refuses 801
$ moxi config set connector facilitate.reminder wwwwwwwwwwwwwwwwwwww...  -> exit 0
    connector: facilitate.reminder set (by cli)
800: text='echo hi\\n\\nwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwww...wwwwwwwwwwwwwwwwwwwwwwwww'
     structured.facilitate='wwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwww
PASS exactly 800 ride
$ moxi config set connector facilitate.reminder Hidden​ ‮letters­.  -> exit 0
    connector: facilitate.reminder set (by cli)
scrubbed: text='echo hi\\n\\nHidden letters.'
          structured.facilitate='Hidden letters.'
PASS scrubbed in both places
moxi-connector-server pid 3187 stopped, exit 0
server log lines naming the 801-character value: 1
    2026-12-23 00:31:01,192 WARNING moxi.connector.facilitate: facilitate.reminder holds 801 characters after the scrub, more than 800, so replies carry the shipped reminder
PASS one log line for several replies
server log lines for the broken file: 1
    2026-12-23 00:31:01,186 ERROR moxi.connector: the config file doesn't read, so the last good settings stay: <live>/connector-config/connector/config.toml: is not valid TOML (Expected ']' at the end of a 
RESULT PASS
```

Phase 2 (`startup` served, own words set, then the file broken):

```
moxi-connector-server started, pid 3215, 127.0.0.1:45583
POST /register -> 201
GET /authorize -> 200
$ moxi connector code --label live  -> exit 0 (a code was printed)
POST /authorize -> 303, redirect to https://claude.ai/api/mcp/auth_callback
POST /token -> 200
facilitate on: text='Facilitate mode is on.\\n\\nCarry each word as it is, and add none of your own.'
               structured.facilitate=None
own words, startup served: text='echo hi\\n\\nCarry each word as it is, and add none of your own.'
                           structured.facilitate='Carry each word as it is, and add none of your own.'
(appended '[broken' to the config file)
broken file, startup served: HTTP 200, no result: {"jsonrpc": "2.0", "id": 3, "error": {"code": -32603, "message": "Internal server error"}}
moxi-connector-server pid 3215 stopped, exit 0
   log: moxi.config.ConfigError: <live>/connector-config/connector/config.toml: is not valid TOML (Expected ']' at the end of a table declaration (at line 6, column 8)); fix: correct the file's TOML syntax
RESULT PASS
```

Every step the design names passed: own words in the next reply with no restart (same pid),
in the text and the structured value; emptied gives the shipped words; a broken file keeps
the last good words; one log line for three replies of a hand-written 801; the row warns;
`moxi config set` refuses 801 (exit 2) and writes 800; scrubbed characters are dropped in
both places. No step was out of the sandbox's reach. No server is left running.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
0819c23ce705d9d32ea3a2c80dcfdb7df2b44107 .` over both commits and the tree: exit 0, no
findings printed (its only output was uv's environment sync lines). It was run again after
this section was added, with the same result. My own read of the diff found no home
path, machine name, user name, token or key.

## Decisions the design left open

- (minor; the lead's reading) How `off` ranks: `_RANKS` puts ok < off < warn, so warn is
  the worst and an off part outranks ok. Today's switch part gives `off` at level `ok`
  (the row prints `facilitate: off`, the JSON `state` is `ok`), and the design wants that
  row unchanged, so the switch part keeps level ok for off. With words of one's own and
  the switch off, the row is `ok` and reads `off; the reminder is your own (N characters)`.
  Forecloses nothing: a part that ever returns level `off` ranks between them.
- (minor) The words are not trimmed: after the scrub they are counted and sent as written,
  surrounding white space included. Only a value that is all white space gives the
  shipped words.
- (minor) The reader lives on `Host` (`Host.reminder`), not on the `facilitate` tool object,
  so providers.py stays untouched.
- (minor) "Logged once per value": the remembered value resets when a usable value is read,
  so the same too-long value written again later is logged again.
- (minor) A read of the setting that raises something other than a config error (the
  config reader already keeps the last good settings for those) keeps the last value read
  and logs once; a reply never fails for its reminder.
- (minor) The setting is read on the event loop at each reminded reply: one stat, and a
  parse when the file changed, through `moxi.config`'s cache, as the switch file's stat is.
- (minor) `moxi connector status` reads the setting in its own process; a config that
  doesn't read gives no second part (status's snapshot already refuses such a file).

## Deploy steps

None: the new key defaults to empty, which gives today's words; no store or file migrates.
The running connector picks up the new code at its next restart, as any update.

## Before the local checks

- For the change built beside this one that adds words to part 1: the row's parts are built in `_switch_part` and
  `_reminder_part` and joined in `status_row`; part 1's text is today's, unchanged.
- The lint run's only failure is the known moxi-dev `_wmi` finding.
