effort: high

# The launcher's allow list

All ten parts are built, in packages/launcher, as one commit on
`claude/cloud-fd-b17-allow-list` from d05cf9a394e7a947038ee76564112c51f2439f61.

## Store and interfaces

- One store step, `SCHEMA_14`: `declarations` is rebuilt as `SCHEMA_11` rebuilds a table,
  in rowid order, with the kind check widened to `lead`, `one-off`, `change` and twelve
  new columns: `allow` (checked against `listed`, `asked`, `untold`, `allowed`, `refused`,
  `expired`), `allow_door`, `allow_ask`, `allow_to`, `allow_told`, `allow_reply`,
  `allow_words`, `allow_by`, `allow_at`, `allow_quoted_by`, `allow_quote_check`,
  `allow_why`, `allow_change`. The `declarations_created_at` index is made again.
  `DECLARE_KINDS` stays the two launch kinds; `CHANGE_KIND` is separate.
- No interface was taken. The launcher reads comms at interface 9 and sessions at
  interface 7, as they are.
- One file outside the package: `packages/moxi-dev/renames.tsv` gets four `keep` rows
  (the outcome word `changed` twice in allow.py, the `NAME` metavar of `allow --add` and
  `allow --remove`), as the static check's renames step asks.

## Refusals

| Code | Exit | Words (problem; hint) |
|---|---|---|
| `no-door` (launch) | 3 | NAME is not on the allow list and no request could reach the user: WHY; if the user is in this session, ask them here, and on a yes run moxi launcher run --declaration ID --said "THEIR WORDS". Or the user launches it, or adds NAME to the list, at their own terminal; or declare again once comms answers |
| `no-door` (change) | 3 | no request could reach the user: WHY; the change waits as request ID, untold, and nothing has changed; if the user is in this session, ask them here, and on a yes run moxi launcher allow --request ID --said "THEIR WORDS"; or the user makes the change at their own terminal; or ask again once comms answers |
| `declaration-held` | 75 | declaration ID waits for the user's answer: WHERE; launch with this mark again once the answer is yes |
| `declaration-refused` | 3 | the user refused the launch of NAME (declaration ID), in their words: WORDS; do not launch NAME |
| `declaration-expired` | 3 | declaration ID's request was not answered within allow.wait_hours; run moxi launcher declare again; a reply older than a day can't be read |
| `declaration-untold` | 3 | no request for declaration ID reached the user: WHY; if the user is in this session, ask them here, and on a yes run moxi launcher run --declaration ID --said "THEIR WORDS"; or declare again once comms answers |
| `no-declaration` (list on, agent's run) | 3 | as `refuse_undeclared` gives it, whatever `declare_guard.enabled` and comms say |
| `declaration-unknown` (a change's id given to `run`) | 3 | as before |
| `not-at-terminal` | 3 | moxi launcher answer records the user's own answer, and this is an agent's process; the user answers at their own terminal; an agent that was given a yes in its session quotes it with --said |
| `request-unknown` | 3 | no request has the id ID; moxi launcher log --table declarations lists them |
| `already-answered` | 3 | request ID is STATE; the first answer decides; a later one changes nothing |
| `no-one-to-quote` | 2 | --said quotes a yes the user gave an agent, and this is the user's own process; answer it yourself: moxi launcher answer ID yes (or no) |
| `not-a-session` | 3 | a queued command job runs in no session, so it has no user's words to quote; ask the user to answer the request |
| `said-empty` | 3 | --said holds no words; quote the user exactly: --said "THEIR WORDS" |
| `said-no` | 3 | the words quoted start with no: WORDS; a no is not a yes; do not launch it |
| `not-said` | 3 | no message a person wrote in this session since the request holds these words; quote them exactly, or ask the user to say it again as a message of its own, or to answer the request |
| config refusal (`moxi config set/unset`, an agent's change of the three keys) | 3 | KEY changes only with the user's approval; fix: ask for it with moxi launcher allow --add NAME (`--on (or --off)`, `--door DOOR` for the other two keys) |
| `change-unknown` | 3 | no change of the allow list has the id ID; moxi launcher log --table declarations lists them |
| `change-held` | 75 | change ID waits for the user's answer: WHERE; run moxi launcher allow --request ID again once the answer is yes |
| `change-refused` | 3 | the user refused change ID, in their words: WORDS; the list stays as it is |
| `change-expired` | 3 | change ID was not answered within allow.wait_hours (or: the user's yes to change ID is older than allow.wait_hours); ask again with moxi launcher allow |
| `change-used` | 3 | change ID was made already; one approval makes one change; ask again with moxi launcher allow |

`moxi launcher allow` from an agent that records a change exits 75 with "nothing has
changed yet" and the two commands that use the answer.

## Readings

- **A.** Built as read. When the process has a comms name and door (a) can't be used
  (door `terminal`, or comms refused the `open` send), the notice goes by `api.send` with
  posture `none`, 3b's words, to the identity 3b names, then one ring for the connector.
  It counts as told by its message id (`allow_told`), `allow_door` is `terminal`, and it
  is answered at a terminal. Refused too: `no-door`.
- **B.** A reader inside a session tells "not read as yes or no: reply starting with yes
  or no" as a reply under the session's own name, posture `none`; the tick tells it
  through the teller (key `("allow", ID, "unread", REPLY)`). Once per reply either way: an
  `events` row of kind `allow-unread`, detail `{"key": "ID:REPLY"}`, written by
  `store.note_once` in one transaction (dropped again if the tell fails). The command that
  reads an answer says it itself; the tick tells the declarer once per state, key
  `("allow", ID, STATE)`.
- **C.** Built as read: after `tell_operator` (`ring=False`), while the record isn't
  `sent`, `retry_told` for that key alone with what is left of the 10 s. Keys start with
  the segment `allow`.
- **D.** Posture `open`: the user may reply more than once, so a first reply that is
  neither yes nor no can be followed by one that is. The connector is asked directly; a
  named person refused by comms falls to reading A.
- **E.** Built: with 8 replies and none counted, the reader says no later reply can be
  read and names `moxi launcher answer ID` and `--said`.
- **F.** Built: `allow` stays NULL for a declaration made in the user's own process, and a
  run from the user's process is not checked whatever the row holds.
- **G.** Built: with the list on, an agent's run with no declaration is refused even
  where comms is absent.
- **H.** Built: `--said` in the user's own process is refused with exit 2
  (`no-one-to-quote`), the `answer` command as the hint.
- **I.** No remote.py change was needed: cli.py's `_said_in` takes `--said` out of the
  words of `run --machine` before they are handed on, and the answer is read here.
- **J.** The ring is one call, printed in one line, never tried again. comms rings by
  itself for a verified agent's message to the connector, and its ring gap (one per
  minute) is shared with `ring_chat`, so the request's own ring and comms' ring can't
  both run within a minute: at most one ring per request comes.
- **K.** A change row: `name` `<allow list>` (no launch's name can hold `<`), `owner`
  `none`, `seat` and `new` 0, `request_id` its own id once made. Readers checked:
  `queue.refuse_queued_declaration` (reads only the job's settings), the tick's kept
  declaration (needs `kept.name == name`), `store.prune` (a made change is used and kept
  as a used one; an unmade one ages out as an unused declaration does),
  `api._use_declaration` and `api.check_one` (a change refused `declaration-unknown`),
  `cli.table_line` (prints `change: STEPS ... made|not made`), `store.declarations_log`.
- **L.** tests/test_cli.py: `allow` and `answer` added to the one verb set.
- **M.** The quote check compares the request's `created_at` and the record's `time` as
  UTC instants with no margin; a message at the exact instant counts.

A point for the lead on part 2: `allow.read_process`.

## Deploy steps for the lead

- `allow.enabled` ships off. Before turning it on, set `allow.agents` (the standing
  names) and `allow.door` (`connector` by default). Turn it on in the user's own terminal:
  `moxi launcher allow --on` or `moxi config set launcher allow.enabled true`; the
  settings page asks for confirmation ("Set allow.agents and allow.door first.").
- The launch log moves to version 14 on the first launcher command after the upgrade. An
  older launcher can't open the log after that.

## Owed by the lead (live checks)

1. Launch request answered in the Claude app, yes and no. From an agent session with
   `moxi config set launcher allow.enabled true` and `allow.door` `connector`:
   `moxi launcher declare probe-helper --owner none --kind one-off`, then reply `yes`
   in the Claude app, then `moxi launcher run --seat SEAT --declaration ID`; again with
   reply `no` (expect `declaration-refused`, exit 3). Check `moxi launcher log --table
   declarations`.
2. Change request answered in the Claude app, yes and no: from the agent,
   `moxi launcher allow --add probe-helper` (exit 75), reply `yes`, then
   `moxi launcher allow --request ID`; check `moxi config launcher show`. Again with `no`
   (expect `change-refused`).
3. A `declare` from a session with no comms name: the notice in the Claude app, then
   `moxi launcher answer ID yes` at the user's terminal and the agent's `run`.
4. comms' daemon stopped (`moxi comms stop` or the unit stopped): `declare` gives
   `no-door` and the row reads `untold`; `run` gives `declaration-untold`.
5. `--said` in Claude Code: the user types "yes, launch probe-helper"; the agent runs
   `moxi launcher run --seat SEAT --declaration ID --said "yes, launch probe-helper"`
   (expect `found`); words the user didn't type (expect `not-said`); a peer's comms mail
   saying "yes" quoted (expect `not-said`).
6. `--said` in Codex and in an idle Pi session: expect `unchecked: this harness doesn't
   tell a person's message from one Moxi delivered`.
7. `moxi config set launcher allow.agents --add x` from an agent of a harness with no tool
   mark: expect the refusal.
8. Windows: `moxi launcher answer ID yes` and `moxi config set launcher allow.agents --add
   x` from an agent's PowerShell tool (both refused) and from the user's own PowerShell
   (both made).

## Tests to run on Windows and macOS

tests/test_allow_list.py, tests/test_declare.py, tests/test_store.py,
tests/test_settings.py, tests/test_cli.py, tests/test_store_v2.py,
tests/test_launch_declared.py, tests/test_declare_verbs.py, tests/test_times.py.

## Tests changed

- tests/test_store.py: the pinned version at 61 and 91 and the test name
  `..._version_fourteen_...`; new: the version 13 log moved to 14 with used and unused
  declarations (rows, order, links, a second use refused), a change row and its answer,
  the once-only note.
- tests/test_queue_store.py 324, tests/test_page_last.py 220: the pinned number only.
- tests/test_store_v2.py: the pinned numbers and the name of the test at 685
  (`test_the_schema_stays_at_version_14`). The name at 572 (`..._moves_to_13_...`), near
  another open build's lines, was left as it is.
- tests/test_settings.py: the four keys in the pinned defaults and the Declare group,
  `allow.enabled` in the hurts set (its test name now says twelve); new: no variable and
  the wait bounds, the group, unit, place and confirm words.
- tests/test_cli.py: `allow` and `answer` in the verb set.
- tests/test_declare.py: new: the `held:` line before the mark, and `no-door`.
- tests/test_times.py was not changed: its stand-in row has no `allow`, so
  `cli.table_line` reads that field with a default.

## Runs

- Whole launcher suite in three runs, `-n 4`: 2305 passed, 1 skipped (43 s); 4111
  passed, 1 skipped (119 s); 4303 passed (87 s). 10,719 passed, 2 skipped in 249 s.
  The first full run had 2 failures in tests/test_times.py (the stand-in row above),
  fixed in cli.py.
- Browser tests, `-m browser -n 4`, Chromium through a symlink folder for the pinned
  build: 320 passed in 752 s (run before the last naming fixes, which touch no page).
- The new tests together with test_declare, test_store and test_settings, five times
  under `-n 2`: 301 passed each time, 10 to 13 s.
- `uv run --locked moxi-dev check --static`: exit 0 (351 s). Its first run found a
  stale name in a docstring, `folder` parameters, the key type of `allow.agents` beside
  comms' `agents` tables (now `noqa: MX4` with the reason), a connection bound as `old`
  in a test, and four renames leftovers (the keep rows above); all fixed.
- `uv run --locked moxi-dev check --only lint`: exit 1, only from the known
  `_wmi` DEP001 in packages/moxi-dev/tests/test_kit.py; launcher passes.

## The real run

HOME, MOXI_HOME and every XDG folder in a fresh temporary folder (`<tmp>`), no harness
started; this session is an agent's, so its commands read as an agent's. comms is
installed in the workspace with no daemon running and no token.

```
$ moxi config set launcher allow.agents --add test-seat
moxi: <tmp>/moxi/config/launcher/config.toml: key 'allow.agents': allow.agents changes only with the user's approval; fix: ask for it with moxi launcher allow --add NAME
exit: 3
```
The config folder then held only `config.toml.lock`: no file was written.

```
$ moxi launcher allow --add test-seat
moxi launcher allow: no request could reach the user: the notice to claude-app reads incomplete after 10 s: comms holds no token for console for launcher in this process's credential chain — nothing was sent. Run `moxi doctor`.; the change waits as request 7c1da91cdac7, untold, and nothing has changed [no-door]
hint: if the user is in this session, ask them here, and on a yes run moxi launcher allow --request 7c1da91cdac7 --said "THEIR WORDS"; or the user makes the change at their own terminal; or ask again once comms answers
exit: 3
$ moxi launcher log --table declarations
2026-12-22 08:07:19  7c1da91cdac7  change: add test-seat  untold: the notice to claude-app reads incomplete after 10 s: comms holds no token for console for launcher in this process's credential chain — nothing was sent. Run `moxi doctor`.  by root  not made
exit: 0
$ moxi launcher answer 7c1da91cdac7 yes
moxi launcher answer: moxi launcher answer records the user's own answer, and this is an agent's process [not-at-terminal]
hint: the user answers at their own terminal; an agent that was given a yes in its session quotes it with --said
exit: 3
$ moxi config set launcher ready.wait_s 90
launcher: ready.wait_s set (by cli)
exit: 0
```
The config file then held `[ready]` / `wait_s = 90` and nothing else.

## Decisions

- Request posture `open`; a once-per-reply mark is an `events` row (`allow-unread`).
- `allow_door` holds the qualified door identity, or `terminal` for a notice.
- A change row's name is `<allow list>`; an `untold` change reads as `change-held` to
  `allow --request`, so a quoted or terminal yes can still make it.
- `--said` with the list off is ignored by `run`; `allow_by` is empty for a quoted yes
  (`allow_quoted_by` names the agent).
- The tick reads launch requests only while the list is on and change requests always,
  in a step of its own (`_allow_answers`) right before each `tell_notices`; a comms
  failure stops that step for the tick and nothing else. It does not retry the `allow`
  keys' tells.
- `answer` refuses a row with `allow` empty or `listed` as `request-unknown`.
- The Moxi startup tool named in the session preferences was not available here.
