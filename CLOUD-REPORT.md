# Cloud build report: Pi endpoint tests and the Pi extension (packages/turns)

Start commit: `4e2026c79531d67fd7c9ba5827eac3fa53298d12` (empty `[skip ci]` commit on
`aa5d2c779841e1b3a9b7c51228c6f8425f521413`), branch `claude/cloud-pi-b1-turns-endpoint`.
Only `packages/turns` changed. Nothing in `packages/moxi` or `packages/moxi-dev`.

## Commits

### 1. `b728ccf45d3a47bca47d7e37d2a3bd3c16d97fba` turns: test Pi's endpoint half and document it

- `tests/test_pi_endpoint.py` (new, 32 tests): `PiHarness` under a real `LegServer`,
  driven through `claude_runner.FakeRunner`/`post`.
- `README.md`: Pi in the opening line; a paragraph on Pi's endpoint (experimental, the
  leg it speaks, submits/steers/held steers, commands, no subagents or shells, the
  prompt's hold answered at once with `/ask/hold` and `/report/hold-release`, the
  prompt-bound let-go); a paragraph on `api` (prompt events) and `record_path` (ready
  events).
- `CHANGELOG.md` (Unreleased): Pi's endpoint half and the two routes; `api` and
  `record_path`.
- `tests/write-sites.txt` (one line, sorted): `src/moxi_turns/pi_endpoint.py run os.fdopen`.

### 2. `f5ac074cde3a2ebc2fcf447dfa505107cedd9175` turns: ship the Pi extension

- `src/moxi_turns/pi-extension/moxi-turns.ts` (new): the extension.
- `tests/fake_pi.py` (new): stub Pi under Node (`DRIVER`), the fake endpoint
  (`endpoint_main`), a runner for turns' own Pi endpoint with a test prompt row
  (`real_endpoint_main`), and `run()` to place the extension and run a scenario.
- `tests/test_pi_extension.py` (new, 31 tests, needs Node with type stripping).
- `README.md`: a paragraph on the extension (file, endpoint lookup, settings file and
  keys, one endpoint per process, guards and the removal stand-in, compaction variable,
  append-only); a Requirements line for Pi (experimental, written against 1.9.0).
- `CHANGELOG.md`: one entry for the extension.
- `src/moxi_turns/pi_endpoint.py`: `SETTINGS_FILE = "moxi-turns-pi.json"` (with its keys
  documented) and in `__all__`.

## Changes to the already-committed files, and why

- `pi_endpoint.run` writes the leg through `os.fdopen(os.dup(1))`, which the module
  contract (check 8, `tests/test_contract.py` and `tests/test_page.py::test_turns_works_without_the_ui`)
  refuses unless listed. The whole suite had not run on this branch, so the fault was
  open. Fix: one line in `tests/write-sites.txt`, the same site Claude's `main` has
  listed. This is a file beyond the six. The suite demanded it, so it went into commit 1.
- `pi_endpoint.py` gains `SETTINGS_FILE`. The design asks that the settings file's name
  be "one constant in the extension and in pi_endpoint.py". A test holds the two equal.
- No behavior change to any committed Python. I found no fault in `PiHarness` or in the
  endpoint core's hold split.

## Tests added and what they prove

`tests/test_pi_endpoint.py`:
- the hello names `harness: "pi"`, leg 6, a table, no `stop_after_clear`; no socket until
  the session id; the session's capabilities are `PiHarness.can`.
- a ready ask with `session_file` gives a `ready` event with `record_path`; the `session`
  report's `session_file` is the record path of a ready that names none.
- a submit is handed as a `submit` line (`refuse_draft` when asked) and tied by a
  `turn.start` naming its delivery; the next submit comes only once the window closes (a
  drop `draft` closes it); a `turn.start` with no delivery or another delivery is the
  person's; `drop busy-turn` reads `Refused("busy-turn")`; `fail` reads Lost/untied; a
  prompt ask naming the open window's delivery carries its `by`/`senders`.
- a steer is an `append` line, `Started` at `append.done`; `append.failed` is
  `Refused("idle")`; a steer reported `append.held` in an aborted run comes back as a
  submit with `steer: true` and its text, `carried` settles it with the ended turn, and
  its submit ties a run that starts.
- a prompt event carries `api`; a prompt with a fired `until-report` child answers at
  once with `hold {id, children, cap_s}` and a non-empty context (the hold's own line);
  `/ask/hold` returns a report that came between the answer and the ask, and one that
  comes during the ask; `launch-failed` ends the wait at once; the cap counts from the
  answer; `hold-release` `aborted` and `no-file` close the hold (a second release is
  false, a later ask gets no lines, the invocation stays open and a later report goes by
  its `late_report`, `next-prompt` here); a release during the ask ends it with no line;
  a bad reason or a missing id is a 400; a hold never asked for is let go at the prompt
  bound counted from the answer; a `none` hold names no hold.
- Claude's prompt with a hold still answers the report in its one context answer, and
  Claude's half answers `/ask/hold` 400.
- `clear` settles `Ran(new id)` at the new session's ready (with `stop_shells`, at its
  `command.done`, with `Shells((), (), complete=True)`); `compact` settles at the later
  of done and its ready (with and without `stop_shells`); `exit` passes at done and reads
  `Ran` once the process is gone; a refused command reads its reason; `live` reads
  `{draft, box}` with `agents` 0; `agents()` is empty and complete.

`tests/test_pi_extension.py` (stub Pi under Node):
- the copies: `REMOVAL_MATCH`, `REMOVAL_DENY` equal the Python ones; `SHELL_TOOLS` is
  `["bash", "powershell"]`; `LEG` equals `claude_leg.LEG`; `SETTINGS_FILE` equals
  `pi_endpoint.SETTINGS_FILE`; no `systemPrompt`/`forceSystemPrompt`/`systemPromptOptions`
  key and no `context` handler in the source; the doctor's "Pi extension" row reads `ok`.
- a start reports `session` (id, file), asks ready `start` with the file, the answer goes
  in as one custom message, and quit ends the endpoint (`--harness pi` on its argv).
- with two copies loaded and a reload: one endpoint, one `session`, one ready, one
  prompt ask, one turn; print mode adds `--headless`; an endpoint named only in the
  settings file is spawned.
- the hold: `/ask/hold` is asked once, when the file exists, after `file-written` and
  inside the context message's `message_start`, before request 1; the report is the
  steer request 1 carries; an `append` the endpoint sent during the hold is kept back and
  carried by request 2; the status is set and cleared; no release.
- an abort during the hold posts `hold-release` `aborted` at once (under 2 s while the
  endpoint holds the ask 5 s), sends no steer, makes no model request, clears the status
  and settles `aborted`.
- a custom-message run with no file posts `no-file` at once and never asks `/ask/hold`.
- a submit ties its run by `delivery` (the prompt ask names it, origin `extension`, `api`
  `anthropic-messages`); the person's next prompt is untied.
- a submit while streaming drops `busy-turn`; one on a draft with `refuse_draft` drops
  `draft`; neither starts a run.
- a steer into an aborted run is reported `append.held` just ahead of that run's
  `turn.complete`, and its held submit's run ties by delivery and carries the text.
- a held submit whose steer is in the session closes `carried` and starts no run.
- guards: a nested `bash` call inside `codemode` and a top-level one are both judged
  (`agentId` null) and blocked with the deny; after-tool is asked for the model's calls
  (`codemode`, `read`) and appended, not for the nested call or the blocked one; usage
  goes to `/report/usage` with the context reading.
- the removal stand-in: no endpoint (`MOXI_TURNS_ENDPOINT` not absolute) refuses `rm`
  with the stand-in reason and runs `ls`, with one notice; a record saying removal off
  lets it run; a judge that misses its deadline refuses `rm` by the record and runs `ls`
  with the break line; a table whose `stand_in` names `removal` refuses with no trip.
- Stop: a reason returns one `custom_message` entry and `continue: true`, the boundary is
  asked again (`stop_hook_active` true), the second request carries the reason.
- compaction: with `MOXI_TURNS_PI_COMPACTION=off`, threshold and overflow are cancelled
  and manual is let through; unset or `on` cancels nothing.
- commands: compact runs `ctx.compact()`, asks ready `compact` and reports done with
  shells; exit reports done then calls `shutdown()`; clear runs `/moxi-turns-clear`,
  whose `newSession()` brings a new session whose ready is `clear` with the new id, then
  `command.done` with `new_session_id`, on one endpoint.
- `live` answers the editor as the box; `before_agent_start` returns only `{message}`.
- a hello naming leg 5, and a `failed` first line, are each said once as an error notice;
  nothing is sent to that endpoint; Pi runs on.
- end to end against turns' own `moxi-turns-endpoint --harness pi` code
  (`pi_endpoint.run`, with one prompt row firing an `until-report` child, cap 0.5 s):
  ready, the prompt answered with the hold, the hold asked once the file exists, its
  line (`[child sub did not report within 0.5 s]`) carried as a steer by request 1.

## Node, and which extension tests ran

- `node --version`: root `v22.23.5`, builder `v22.23.5` (Node at `/opt/node22/bin`,
  reachable by builder). Type stripping is on by default there; every extension test ran
  (31 of 31), none skipped.
- Type check: `npm pack`/`npm install` of `@earendil-works/pi-coding-agent@1.9.0` worked
  through the proxy into a scratch folder outside the repo. `tsc` 5.8.3 (`strict`,
  `erasableSyntaxOnly`, `verbatimModuleSyntax`, `nodenext`) on the extension against
  Pi's real declarations: exit 0, no errors. Reading those declarations also confirmed
  `compact(options)` returns void with `onComplete`/`onError`, that `session_compact`
  (with `reason`) exists, that `sendUserMessage` returns void, that the settle `outcome`
  is `completed | aborted | error` (the Stop ask is skipped on `aborted`), and that
  custom message entries carry `customType`/`details` at the top. Nothing from Pi went
  into the repo.

## Suites (all run as the `builder` user, `UV_PYTHON=3.12`, in `packages/turns`)

- turns' whole suite, final tree: **3241 passed, 8 skipped, 0 failed**, 131 s wall
  (`-n 4`). Skips: no zsh, no pwsh, Windows-only (codex_shell, 3); no Codex program (3);
  no OpenCode (2). None of them are Pi's.
- First whole-suite run (before the fixes): 4 failed. `test_contract` and
  `test_page::test_turns_works_without_the_ui` failed on the unlisted `pi_endpoint`
  write site (fixed). `test_pi_endpoint::test_the_hold_s_cap_counts_from_the_answer`
  failed under load because the launch bound (equal to the cap without `launch_s`)
  could end the invocation `no-word` first. Fixed in the test (`launch_s=30`), and the
  code was right. `test_page::test_the_reach_is_read_again_when_endpoint_json_or_claude_changes`
  failed on the sandbox: `/etc/profile.d` puts root-only `/root/.bun/bin` on every login
  PATH and the test stats `claude` there (`PermissionError`). With `/root` folders
  dropped from builder's PATH it passes. That is an environment issue, not a code fault.
- Commit 1 on its own (clean worktree, no extension files): test_pi_endpoint,
  test_contract, test_hold, test_claude_endpoint, test_endpoint, test_listeners,
  test_doctor: 382 passed. test_keep_sorted errored there only because git refused the
  worktree path for the test user (`rev-parse` 128). It passes in the main checkout.
- Five runs under `-n 2` of the two timing/socket/process files
  (`test_pi_endpoint.py` + `test_pi_extension.py`, 63 tests), final tree: 63 passed ×5
  (19.3 s, 19.4 s, 27.8 s, 19.6 s, 19.1 s). An earlier 5× run before the last amend was
  also 63 passed ×5.
- Static: `moxi-dev check --only` refs, names, ruff, pronouns, machine, times, lint over
  `packages/turns`: clean. Before the extension landed, `refs` flagged cites in the
  committed `claude_leg.py`/`pi_endpoint.py` (`message_start`, `message_end`,
  `pi.sendUserMessage`) that nothing defined. The extension defines them, so they pass
  now. No `.refs-allow` change was needed.

## The public scan

`moxi publishing scan --ci --rev HEAD --from 4e2026c79531d67fd7c9ba5827eac3fa53298d12 .`
first exited **3**, with 2 hits: `session-link` on each build commit's message (a
`Claude-Session:` trailer naming this cloud session's web address, which I had added
from the session's attribution note). The repo's provenance rule refuses session links, and the repo's
rules come before that note. The commits were mine and unpushed, so I removed that one
trailer line from both messages (`git filter-branch --msg-filter`, local range only).
Trees, authors and dates are unchanged, and the old ids were 57401f1a8 and 7addc604c.
Then I scanned again. The second scan's exit code and output are in the final message
of the session (the report commit itself is scanned by it). My own read of
`git diff 4e2026c79531d67fd7c9ba5827eac3fa53298d12..HEAD` found no home path but the
example `/home/you`, no machine or user name, token or key.

## How the extension finds its endpoint; the settings file

`MOXI_TURNS_ENDPOINT` when set: an absolute path is the command. Set but not absolute
means no endpoint, with no fallback, as the Claude runner does. Otherwise the extension
reads `moxi-turns-pi.json` beside it (`SETTINGS_FILE` in the extension and in
`pi_endpoint.py`), with keys `endpoint` (argv list, absolute first word), `guards_seen`
(record path) and `hook_results` (folder). With neither, Pi runs on with one notice and
the removal stand-in. The extension appends `--harness pi`, plus `--headless` in `print`
or `json` mode. The extension reads `endpoint` and `guards_seen`. `hook_results` is
named for the file's writer, but the extension keeps no hook-result record of its own
(see decisions).

## How the stub talks to an endpoint

Most cases use a fake endpoint: a Python script (`fake_pi.endpoint_main`, run through
an executable shebang script given as `MOXI_TURNS_ENDPOINT`) on the leg's own
`LegServer`. It writes the hello (or a plan's `first` line), records every request with
whether the session's file existed as it arrived, answers from a plan (per path, a
`/ask/context` keyed by its event, with optional delays and lines to emit), and writes
lines to the extension when the scenario posts to its `control.sock`. One case runs end
to end against turns' own `pi_endpoint.run` (the `--harness pi` endpoint code) with a
test prompt row put in place of `listeners.load`.

## The removal stand-in in the extension

Copies of `REMOVAL_MATCH` and the removal reason (`STAND_IN_REASONS["removal"]`), held
equal by tests. They apply to Pi's shell tools `bash` and `powershell` by `command`. A
call is refused with the stand-in reason in three cases: (a) before a table made from a
config that reads (none yet, or `guards_ok` false), (b) while the line's `stand_in` names
`removal`, (c) when a judge trip fails or misses its deadline, or there is no endpoint.
Each applies when the removal guard is on by the record, and each refuses only a call
the removal match covers. The record is `MOXI_TURNS_GUARDS_SEEN`, else `guards_seen` in
the settings file. A missing or unreadable record counts as on. Other failed trips
follow the Claude runner's break rules (`on_error` deny refuses, else break lines).
There is no no-nested-agents or question-mode stand-in, since Pi has neither subagents
nor a question tool. Status: built here (no later stage lists the file). **Decision,
minor.**

## Decisions the design left open

- Ready message delivery: `pi.sendMessage(message)` with no options, which stores it in
  the session without a turn, so the next request of any run carries it (a steer-started
  run included). Minor. `nextTurn` was the alternative; nothing is foreclosed.
- `rpc` mode is **not** headless (an RPC client may be a person's editor); only `print`
  and `json` add `--headless`. Minor, one line to change.
- The hold request's own timeout is the session's prompt bound (`prompt_wait_ms` from the
  hello) plus 1 s, cut short by `ctx.signal`. Minor.
- Prompt `origin`: Pi's `input` source (`interactive`, `rpc`, `extension`) passed as is;
  a run started by this extension's custom message is `extension`, and another
  extension's custom message is null. Minor. `prompt.own_origins` would need
  `interactive` to count Pi's typed prompts as own.
- Turn ids are minted as `pi-<uuid>`. The turn's answer is the last assistant text seen
  at `message_end`.
- Usage body: `{usage: {usage: <assistant message usage>, context: getContextUsage(),
  model, provider}}`, outside the queue, at each `turn_end`. Minor. A later usage stage
  may want another shape.
- The Stop ask is skipped when the settle's `outcome` is `aborted` or the signal is
  aborted. It sends `task_types: []` and `crons: 0`.
- `exit` reports its `command.done` before calling `ctx.shutdown()`, so the report lands.
- `compact`: after `ctx.compact()` completes, the extension asks ready `compact` itself
  only when no `session_compact` came meanwhile. Automatic compactions report their
  ready through `session_compact`.
- `clear` refuses `busy-turn` while Pi is not idle. With no session context yet, a
  command reports `failed`.
- A submit checks `isIdle()` before `sendUserMessage` (which is void in 1.9.0) and also
  catches a throw. A busy Pi drops `busy-turn`, and any other throw fails.
- Steers the hold kept back are sent after it ends, also after an abort, where the held
  rule then reports them `append.held`.
- The extension keeps no hook-results record for its own refusals. Refusals the endpoint
  judges are recorded by the endpoint's guard runner as on every harness. Minor; a later
  stage can add it with the settings file's `hook_results`.
- The endpoint's stderr is piped (not inherited, so the TUI is not garbled). Its last 5
  lines are quoted in the loud notice when it dies.
- `MOXI_TURNS_PI_COMPACTION` is read by the extension at each `session_before_compact`.
  It is not declared in `module.py`'s `INTERNAL_ENV`: no test or check asked for it, and
  the launcher stage that stamps it is the natural place. **The lead should decide**
  whether it belongs in `INTERNAL_ENV`/`SESSION_ENV` with that stage.
- Before a hello arrives (at most 2 s per ask), asks wait for it. A report made before
  the hello waits in the queue. The `seq` and queue live in the process-wide holder, so a
  reloaded instance continues the same `seq`.

## Beyond the six files

`tests/write-sites.txt` (the module contract demanded it; see above) and the
`SETTINGS_FILE` addition to `pi_endpoint.py` (the design names the constant there).
With the nine committed files, the stage touches 16 paths, all in `packages/turns`.

## Left unbuilt

Nothing of this stage. Out of scope, as the task says: placing the extension and its
settings file (`moxi install turns`'s Pi step, which writes `moxi-turns-pi.json` with
`endpoint`, `guards_seen`, `hook_results`); launch additions for Pi; Pi tool names in
the Python guard tables; the launcher's compaction stamp; and no live Pi run.

## For the lead

- No deploy step. The extension ships inside the wheel (hatch's `only-include` takes
  `src/moxi_turns` whole).
- Before the local checks: the extension is unproven against a live Pi. Worth checking
  live first: (1) that Pi emits `input` with source `extension` for
  `sendUserMessage` (the tie depends on it); (2) that the context message's
  `message_start` comes after the user message is written to the file (the hold's
  placement); (3) that a steer queued during a `message_start` handler is taken by the
  first request; (4) whether `sendMessage` with no options while idle at `session_start`
  stores the ready context as expected; (5) the stderr notices in TUI mode
  (`ctx.ui.notify`).
- The sandbox's environment gaps: root-only `/root/.bun/bin` on login PATH (one
  test_page case, environment); git 2.43; no system bus or IPv6 (no such tests in turns
  ran into it); browser tests are not in turns.
