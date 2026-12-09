# Cloud report: facilitate mode (connector)

Start commit: f35646caf5fc5c14f226dd2af95245cd200480ea (origin/ci/main). Branch:
`claude/cloud-fm-b1-facilitate-mode`. All four slices are built, each its own commit.

## Commits, file by file

1. `74fe6f31e` connector: keep a facilitate switch per grant in a file of its own
   - `src/moxi_connector/facilitate.py` (new): `facilitate_path` (STATE/connector/facilitate/facilitate.json
     from `Layout("connector").state_dir(env)`), `parse`/`dump` (`{"on": [sorted ids]}`), `View`,
     `Switches` (`view` with the grants store's (mtime_ns, size, inode) stamp, `is_on`, `turn` through
     `files.private_dir` + `files.update` under the lock, stamp reset on its own write), `REMINDER`, and
     the tool's fixed words as constants.
   - `tests/test_facilitate.py` (new): the state tests.
2. `c747d7ff0` connector: serve the facilitate switch as the connector's own tool
   - `facilitate.py`: `Facilitate` (the `Tool`, input `{on: boolean}` required, no other keys, no output
     schema, the fixed description, the four annotations; the call runs `Switches.turn` in the executor;
     an `OSError`/`ValueError` answers `facilitate-unsaved`).
   - `providers.py`: `Registry.facilitate` built in `__post_init__`; `serves_facilitate()`; `tools()`
     puts it after `startup`, before providers; a provider tool of that name is left out with a warn row
     `<module> tool facilitate: left out: the connector serves its own facilitate`; docstring.
   - `app.py`: `Host.__post_init__` sets `registry.facilitate.live = self.live_grants`; `Host.live_grants()`
     returns the ids of the live grants of `self.signin.store` when the sign-in is `OAuth`, else None.
   - `doctor.py`: `_with_withheld` names a withheld `facilitate` as "(the connector)" instead of
     "(no provider declares it)".
   - Existing tests that pin the served tool list now include `facilitate`: test_answers, test_cli,
     test_control, test_door, test_join_read_tools (`OTHERS`), test_page, test_seam, test_signin,
     test_startup, test_withheld.
3. `1dd4e8c88` connector: carry the facilitate reminder on every answer of a switched-on grant
   - `app.py`: `Tools.call_tool` split into `_no_context` (unchanged refusal, no reminder) and `_answer`
     (returns a `Result`); after the tool answered, the switch of `call.grant` is read once and
     `to_mcp(result, reminder=...)` appends `"\n\n" + REMINDER` to the text and sets the structured
     value's top-level `facilitate` (replacing a provider's own). The hang-up answer is a module constant
     `_HUNG_UP` checked by identity and gets nothing. `_listed_schema` gains the third anyOf member.
   - `tests/conftest.py`: fixture `reminded_values` wraps `Tools.call_tool` and checks every structured
     value of a tool with a declared output schema, with `facilitate` added, against the listed schema;
     failures fail the test at teardown.
   - `tests/test_join_comms.py`, `test_join_read_tools.py`, `test_join_project_files.py`: one
     `pytestmark = pytest.mark.usefixtures("reminded_values")` each.
   - `tests/test_answers.py`: the pinned listed schema has the third member.
4. `5af2ca794` connector: show facilitate mode in the call log, status and the docs
   - `provider.py`: `HOST_FIELDS` gains `facilitate` and `reminded`.
   - `app.py`: the host writes `call.fields["reminded"] = True` when reminded, and
     `call.fields["facilitate"] = "on"|"off"` for a saved switch call (not via `ctx.log`); docstring.
   - `facilitate.py`: `status_row(view, grant_rows)`.
   - `cli.py`: `_facilitate_row`; `status` prints `facilitate: off` / `facilitate: on for <n> sign-in(s):
     <labels>` / `warn: facilitate: ...`; `--json` gains `"facilitate": {"state", "detail"}`; docstring.
   - `README.md`: "### Facilitate mode" under "Using it from an assistant app"; the reserved key
     `facilitate` in "Writing a provider" (listed-schema paragraph) and `ctx.log`'s refused host fields.
   - `CHANGELOG.md`: a line under Unreleased. Version unchanged (0.1.2; Unreleased already open).
   - `tests/test_seam.py`: the full row holds both new fields, `set(full.row()) == HOST_FIELDS` holds.

## Tests added (tests/test_facilitate.py unless named)

State: path; missing/empty/unlisted read off; on writes sorted, no repeats, dir 0700 / file 0600;
off removes one id; a write drops ids not in `live` (caller's own kept); the reader re-reads after
another instance's write and not on an unchanged file; own write resets the stamp; seven garbled forms
read all off, log once per change, and the next call replaces the file with one entry; the file holds
ids only; REMINDER's exact text; an unwritable dir raises and leaves the file.

Tool: listed after `startup` and before providers with the exact input schema, no output schema, the
description and four annotations; four bad argument shapes answer invalid-arguments and write nothing;
withheld facilitate is absent and answers unknown-tool; the doctor names it as the connector's; a
provider tool `facilitate` is left out with the warn row; on/off sentences whatever the state; an
unwritable state dir answers `facilitate-unsaved` with its sentence and leaves the file; the write runs
on a thread other than the loop's; through the real sign-in (`door`), a switch call drops a revoked
grant's id.

Reminder: with the switch on, echo (schema), plain (no schema), an error answer, a provider's own
`facilitate` (replaced), unknown-tool, invalid-arguments, tool-error, `startup` and the switch's "on"
each carry REMINDER after one blank line (once), and in `facilitate` where structured; reminded values
validate against the listed schemas; "off" and every later answer carry nothing; a call under another
grant carries nothing; no-context and hung-up carry nothing; tools/list and initialize bodies are
byte-identical on and off; the listed schema admits reminded values against additionalProperties:
false, maxProperties, a conflicting `facilitate` type and a oneOf schema, and still checks values
without the key as before; each installed provider's declared schemas (listed) admit values with the
key and the providers' own schemas are unchanged; the conftest fixture sees answers; REMINDER passes
the scrub unchanged.

What a person sees: call-log rows (facilitate on/off, reminded true, no `reminded` when not, no reminder
text); an unsaved call logs no `facilitate`; `ctx.log(facilitate=...)`/`ctx.log(reminded=...)` raise
ValueError; `status_row` off / on for 3 then 2 then 1 (no-label grant by id, revoked and expired not
counted) / off; `moxi connector status` prints the row off, on and warn, and in `--json`.

## Schema coverage

Through the join tests (all ran, none skipped here), values checked with `facilitate` added: comms
(agents, check_messages, send, send_and_wait), memory (search_memory), notes (list_notes, read_note,
search_notes), projects (list_files, read_file, search_files), sessions (list_sessions, read_session).
Not reached by a join test: memory `recall`, notes `handoff`, rounds (`open_questions`, `answer`),
usage (`refresh_usage`). For those, and every other declared schema, the per-provider test ran for
all seven modules (none skipped): each listed schema is a valid 2020-12 schema and admits sample values
with the key. Since the third anyOf member accepts any object holding a string `facilitate`, that
covers every value those providers can produce; the providers' own tests' values (in other packages)
were not run through the check, since no other package may change.

## Runs (as a non-root user, UV_PYTHON=3.12)

- Connector whole suite: 637 passed, 0 failed, 0 skipped, 1 deselected (tests/test_browser_signin.py is
  marked `browser`, deselected by the package's addopts); 16.2 s (19 s wall).
- tests/test_facilitate.py five times under -n 2: 55 passed each (2.5, 3.3, 3.1, 2.2, 2.2 s). None of
  the new tests waits on time, a process or a socket.
- `moxi-dev check --only` refs, names, ruff, pronouns, machine, times over packages/connector: clean.
  `--only lint packages/connector`: import-linter 2 kept, deptry clean, exit 0.
- Other packages' connector test files, in place, unchanged: comms 146, memory 123, notes 211,
  projects 101, rounds 126, sessions 51, usage 140 passed.
- Providers' `ctx.log` calls naming `facilitate` or `reminded`: none found.

## Failures and their causes

- Adding `facilitate` to every listing broke 23 existing tests that pin exact tool lists; updated.
- My first stamp test counted the writer's parse too; it now counts the reader's re-reads only.
- The first publishing scan exited 3: the four commit messages held a `Claude-Session:` session-link
  trailer, which the repo's provenance rule refuses. I dropped only that line from the four unpushed
  messages (`git filter-branch --msg-filter`, tree unchanged, commit ids changed). The rescan exited 0.

## Scan

`moxi publishing scan --ci --rev HEAD --from f35646caf...`: exit 0 after the trailer removal (first
run: exit 3, `4 hit(s) a public repo can't hold`, all `session-link` in commit messages). My own read
of the diff: no home path, machine or user name, token or key.

## Wiring and the status row

- Grants store: `Host.__post_init__` hands the registry's `Facilitate` a `live` callable,
  `Host.live_grants`, which reads `host.signin` at call time (so a sign-in swapped in after the host is
  built, as tests do, is seen). For `OAuth` it is the ids `grants.is_live` passes in `signin.store`
  with the store's clock and days; for any other sign-in (`Closed`, the test stand-in) it is None, and
  no id is dropped. daemon.py needed no change.
- Status row: computed in `cli._status` from the switch file and `snap.grants.rows` (the doctor's local
  grants view), so it prints whether the process answers or not, in every state. It is not a doctor
  row and not in the process's `status_rows`.

## Decisions the design left open

- A switch call with no grant on the call (a sign-in that admits without one) answers
  `facilitate-unsaved`. Minor; forecloses nothing (the real sign-in always gives a grant).
- An unsaved switch call's row has no `facilitate` field; only a saved call records on/off. Minor.
- The doctor's providers row names a withheld `facilitate` as the connector's. Minor; one dict entry.
- `--json` status carries the row as `"facilitate": {"state", "detail"}`. Minor.
- Labels in the status row drop non-printable characters. Minor.
- `Switches.view` logs a stat error other than a missing file on each call (no stamp to key it to);
  it reads as all off. Minor.

## Left unbuilt

Nothing.

## For the lead

- Deploy: no config or setting; the state file is made on the first switch call. A restart of the
  connector is needed to serve the tool.
- The commit ids differ from the first ones I made because of the trailer removal; content is the same.
- docs/security.md is untouched as asked; it doesn't mention the new tool or the new state file.
