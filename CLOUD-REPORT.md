# Cloud build report: memory indexes Pi, cloud's trigger gate reads Pi's shell calls

## Start

- Branch `claude/cloud-pi-b9-memory`, fetched and checked out; `git rev-parse HEAD` was
  `00212de318ef9d966644eb232dcb5fe017791fa6`, as asked. Everything below is fast-forward
  on top of it.

## Commits

1. `cdd7c93b0` memory: index Pi sessions
2. `0021b4c26` cloud: the trigger gate reads Pi's shell calls
3. `41ecb7e34` memory, cloud: keep the static checks' names and renames passing (a fix
   found by the static steps: one test name, and cloud's `__all__` layout; see below)
4. the report commit (`cloud report [skip ci]`), to drop

## Memory (first commit)

File by file:

- `src/moxi_memory/settings.py`: `HARNESSES` = ("claude", "codex", "opencode", "pi"), so
  config `harnesses` may name `pi` and the check's message lists it. `pi` goes last: the
  tuple's order is the order output (status's backlog, setup's lines, the doctor) and
  `--harness`'s choices follow, so it is not sorted.
- `src/moxi_memory/settings.toml` (beyond the design's list): `harnesses` default gains
  `pi`, doc line "any of claude, codex, opencode and pi".
- `src/moxi_memory/ingest.py`: in `read_source`, for a Pi source, every record
  `api.pi.is_carried` marks is left out before `rows.convert`. The "Which sources"
  docstring says Pi sessions are main sessions and how a fork's carried records are treated.
- `src/moxi_memory/connector/tool.py`: `HARNESSES` gains `pi` (the `harness` enum), and
  the DESCRIPTION names Pi beside Claude Code, Codex and OpenCode. The DESCRIPTION is a
  fixed string today (it doesn't read display names), so Pi is written there as the
  others are.
- `src/moxi_memory/search.py` (a neighbour file, beyond the design's list): the
  docstring's harness values gain `pi`.
- `src/moxi_memory/additions.py`: docstring only: Pi has no permission system, asks
  nothing, needs no rule, and memory names none. No `pi` key in `tool_permissions`.
- `README.md`: opening line, `--harness`, the read line's `--harness pi` for a Pi hit,
  "What each session gets" (a Pi session gets none of the start line/reminders: no install
  places turns' Pi extension and Moxi launches no Pi session, so Pi sessions are indexed by
  the catch-up walk alone), the launch additions paragraph (Pi asks nothing, no rule), the
  subagents paragraph (Pi has none; a fork's copy lands once, under the parent, with the
  cost), a Pi line in the retention list, the settings table, `search_memory`'s harness
  values.
- `CHANGELOG.md`: one entry under "## Unreleased".
- `tests/test_ingest_pi.py` (new), see Tests.
- Pins that gain Pi's member, nothing else: `tests/test_settings.py` (default
  `harnesses`), `tests/test_connector.py` (the `harness` enum), `tests/test_cli.py`
  (`status --json`'s `backlog` gains `"pi": 0`), `tests/test_doctor.py` (the ingest row
  also says `pi: nothing to read, no root at`), `tests/test_setup.py` (a fresh setup's
  "no sessions found" lines include Pi; `_harness_name("pi") == "Pi"`). Test configs with
  an explicit `harnesses` list are unchanged. `test_the_additions_let_the_two_commands_run_in_claude_and_opencode`
  is unchanged and passes.

ingest.py's harness branches and Pi (none needed a change):

- `source_key`: Pi falls to `str(src.path)`, its file, as Claude Code's and Codex's.
- `main_of`: called only for Codex spawned threads and OpenCode children; never for Pi.
- `classify`: Pi falls to `Role(own, src.agent_id)`, and a Pi source's `agent_id` is None,
  so `Role(own)`.
- `read_subagents`: sessions' `SUBAGENT_READERS["pi"]` is `_no_subagents`, so a Pi
  session lists none (`read_session` calls it only with `index.include_subagents` on).
- The walk's subagent step stays Claude Code's only (`harness == "claude"`).
- `_lookup`: Pi falls to `_session_of(harness, root, path)`, which sessions answers for Pi.
- `--turn pi <id>` and `--gone pi <id>` go through `read_session` -> `find("pi", id)`, as
  for the others (the new test's turn read shows it).
- `rows.line_id` (read only): Pi records fall to `<source>@line:<n>`.

## Cloud (second commit, and the fix)

- `src/moxi_cloud/guards.py`: `CALLS` gains `"pi": ("bash", PI_POWERSHELL_TOOL)` (the
  existing rows and their order kept). `DECLARED_CALLS` is the rows whose harness
  `moxi_turns.guards.HARNESSES` lists at import (read with `importlib.import_module`, as
  sessions' guards does), and the `Guard`'s `calls` is `DECLARED_CALLS`: at the start
  commit the guard declares exactly what it did, and Pi's row comes on by itself once turns
  lists `pi`. `PI_POWERSHELL_TOOL = "powershell"` sits beside `POWERSHELL_TOOL`.
  `shell_dialect` reads Pi's `powershell` as PowerShell on every system (only when the
  harness is `pi`, so no other harness's reading changes) and Pi's `bash` as `sh`
  everywhere. The judge itself is unchanged: it reads `command` for every non-trigger
  call. The module docstring names Pi's calls and their dialects, says Pi's row is
  declared only once turns' table lists Pi, and that a nested `codemode` call is judged
  as the model's. The guard's `doc` is unchanged.
- `__all__`: gains `DECLARED_CALLS`, in sorted place. `PI_POWERSHELL_TOOL` is NOT in
  `__all__`: the renames step (`packages/moxi-dev/renames.tsv` line 8841, a `keep` row)
  pins the exact text of guards.py's `__all__` line that holds `"NAME"`, and a sorted
  `PI_POWERSHELL_TOOL` would have to go into that very line. Changing renames.tsv is
  outside memory and cloud, so I kept that line byte-identical. For the lead: to export
  the constant, add it in sorted place and update that keep row's scope text to the new
  line.
- `tests/test_guard.py`, see Tests.
- `README.md` (beyond the design's list): the shell paragraph names Pi's `bash` and
  `powershell`, how each is read, that a `codemode` script's call is judged as the
  model's, and that on Pi the gate runs only where turns serves Pi's endpoint (not on
  Windows) and only once turns' guard table lists Pi.
- `CHANGELOG.md` (beyond the design's list): one entry under "## Unreleased".

## Tests added or changed

memory, `tests/test_ingest_pi.py` (skips on Windows as test_ingest.py does; Pi sessions
built with `api.testing.PiSession` under `api.root("pi")`, which is the sessions folder the
`--<cwd>--` folders sit in under the test fence):

- `test_a_walk_indexes_a_pi_session_under_pi_with_its_cwd`: a walk reads one source, every
  row is `harness = "pi"`, the session's id, no agent; the session table's `cwd` is the
  header's.
- `test_a_turn_read_takes_what_the_session_added_since_its_cursor`: `run("turn", "pi", sid)`
  twice; the second adds only the new prompt and answer.
- `test_a_fork_is_its_own_main_session_and_its_copied_turns_give_no_rows`: a parent and an
  `api.testing.fork` with its own turn; the parent's texts are stored once under the
  parent, the fork's own under the fork, both sessions have table rows; a turn read of the
  fork changes nothing. Checked to fail with the filter taken out.
- `test_search_finds_a_pi_hit_and_filters_by_harness`: `search` finds the Pi and Claude
  hits; `harness="pi"` keeps only Pi's.
- `test_config_harnesses_without_pi_reads_no_pi_session`: a walk and a `--turn pi` with
  `pi` left out index nothing.
- `test_the_search_tool_takes_pi_as_its_harness`: the tool's enum takes `pi`; the
  description names Pi.

cloud, `tests/test_guard.py` (each passes at the start commit and after turns lists `pi`):

- `test_pi_s_shell_calls_are_declared_and_covered_once_turns_lists_pi`: turns'
  `HARNESSES` patched to include `pi` only if absent, guards reloaded: the declared calls
  equal `CALLS` with Pi's row, no problems; the `covered` cases asked for (bash and
  PowerShell `claude --cloud` covered; `ls -la` and `read` not). Reloaded again in
  `finally`.
- `test_pi_s_row_is_left_out_while_turns_doesn_t_list_pi`: `pi` taken out, reloaded: no
  Pi row, the other rows unchanged, no problems, turns' loader loads it with no problems.
  Reloaded again in `finally`.
- The dialect table gains Pi's five rows; the old rows are unchanged.
- `test_a_pi_shell_start_is_judged_against_the_cwd_s_repo[bash|powershell]`: a refused
  start with `harness="pi"`, an admitted one recorded `via: shell`; its docstring says a
  `codemode` call reaches the judge the same way.
- `PASSING` gains a Pi `bash` `ls` and a Pi `powershell` `Get-ChildItem`, so
  `test_a_passing_call_never_imports_the_gate` covers Pi.

No test added waits on time, a process or a socket, so no five-times runs were needed.

## Pi's files read (`npm pack @earendil-works/pi-coding-agent@1.9.0` and `@earendil-works/pi-codemode@1.9.0`, in a scratch folder outside the checkout; Pi was never run)

- Shell tools and `command`: `dist/core/tools/bash.js` (schema `command: Type.String`,
  "Shell command to execute"), `dist/core/tools/powershell.js` (`name: "powershell"`,
  the same shell tool definition, its command passed to the PowerShell shell config),
  `dist/core/tools/index.js` (both tools built by name, `bash` and `powershell`).
- What `bash` runs on Windows: `dist/utils/shell.js` `getShellConfig`: a configured
  `shellPath` if set, else Git Bash under Program Files, else Git Bash found through git on
  PATH, else `bash.exe` on PATH (Cygwin, MSYS2, WSL), else an error. So a POSIX bash; it is
  read as `sh`. A user-set `shellPath` could name another program; it is still run as
  "bash" and read as `sh`.
- codemode: `dist/extensions/codemode/tool.js` (header: nested calls run through
  `ctx.executeTool`, so `tool_call`/`tool_result` hooks apply as for direct calls),
  `execute.js` (each sandbox tool's `execute` calls `ctx.executeTool`), and pi-codemode's
  `dist/runtime/vm.js` (a QuickJS sandbox whose only bridge kinds are `call` (a tool),
  `global` (the `models.*` globals), `output` and `done`). No file of either package's
  codemode imports `child_process` or spawns; a script cannot start a process or run a
  command without a nested tool call. See "for the lead" on `models.*`.
- turns' extension (`packages/turns/src/moxi_turns/pi-extension/moxi-turns.ts`): the
  guards comment near 107 says every tool call, nested ones included, is matched as the
  model's; the `tool_call` handler near 1302 calls `guardCall(event, ...)`, which takes
  `toolName` and `input` from the event with no check of `parentToolCallId`, and asks
  judge entries on `/ask/guard` with that tool and input. Only the `tool_result` side
  reads `parentToolCallId` (to skip after-tool lines for nested calls).

## Runs (as user `builder`, UV_PYTHON=3.12, uv with native TLS; no split was needed)

| run | result | wall |
|---|---|---|
| memory whole suite, after slice 1 | 738 passed, 1 skipped, 0 failed, 0 errors | 22 s |
| memory whole suite, final | 738 passed, 1 skipped, 0 failed, 0 errors | 22 s |
| cloud whole suite, after slice 2 | 271 passed, 0 failed, 0 skipped | 9 s |
| cloud whole suite, final | 271 passed, 0 failed, 0 skipped | 8 s |
| connector tests/test_join_read_tools.py (final) | 6 passed | 3 s |

During slice 1, one pin failed as expected and was given Pi's member
(`test_status_counts_a_harness_with_no_root_as_nothing_behind`).

## Static and lint

- `moxi-dev check --static` (first run): names fail (MX3: my test name said "folder") and
  renames fail (guards.py's `__all__` line pinned by a keep row). Both are this stage's
  and fixed in the third commit.
- `moxi-dev check --static` (final, at the fix commit): exit 0, tags, refs, names, ruff,
  renames, release, pronouns, machine, times, reads all pass; 245 s.
- `moxi-dev check --only lint`: exit 1, from moxi-dev only: `tests/test_kit.py:820:12:
  DEP001 '_wmi' imported but missing from the dependency definitions`. memory's and
  cloud's import contracts are kept and their deptry runs find nothing. moxi-dev is
  untouched here, and `--only lint` in a worktree of the start commit fails the same way
  (exit 1, the same DEP001 at `tests/test_kit.py:820:12`): pre-existing, from this
  sandbox's environment (the Windows-only `_wmi` module). Worktree removed afterwards.
- The machine-text step ran (it passed); no private-names problem showed.

## Scan

First run (`moxi publishing scan --ci --rev HEAD --from 00212de31... .`): exit 3, three
hits, one per build commit: `message line N, session-link: Claude-Session: <session link>`
(the session-attribution trailer the cloud harness asked for; the repo's provenance rule
refuses it). Those commits were local and unpushed, so I removed only that trailer line
from their messages (`git filter-branch --msg-filter`, the trees unchanged, each message
still ending in `[skip ci]`; commit ids above are the rewritten ones) and ran the scan
again: exit 0, no hit (its only output was uv's own deprecation warning). The scan was run once more after this report was final: exit 0.

## Decisions the design left open

- A fork's carried records (major in effect, narrow in mechanism): ingest leaves out every
  record `api.pi.is_carried` marks before `rows.convert`, so a fork's rows are its own
  turns and the parent's text lands once, under the parent. Cost: a search finds the
  copied part only under the parent, and when the parent's file is gone or in a folder
  memory doesn't read, the copy is not indexed at all. I found nothing in memory that
  needs the copied rows under the fork: export's "a fork's own turns" already keeps only a
  launched fork's rows from its fork point on, which this agrees with. rows.py's key and
  sessions are unchanged. It forecloses nothing: dropping the filter brings the copy back
  on the next rebuild.
- `pi` in the default `harnesses` (minor): a fresh install indexes Pi as it does the
  other three; an existing config with an explicit list is unchanged.
- The README's words on what a Pi session gets (minor): only what is true at this commit,
  that Pi sessions are indexed by the catch-up walk and get no start line or reminder.

## Design differences

- memory's additions: the design lists additions.py; I added no Pi rule (Pi asks
  nothing, and at the start commit turns' additions would refuse memory's whole
  contribution for an unknown harness). Only the docstring changed.
- cloud's Pi row is declared only once turns' guard table lists Pi (`DECLARED_CALLS`);
  until then cloud's guard does not run on Pi at all.
- `PI_POWERSHELL_TOOL` is not in `__all__` (renames keep row, above).

## For the lead

- No rule, tool list, run limit or permission was widened. memory names no Pi rule.
- codemode's `models.*` globals (`dist/extensions/codemode/execute.js`
  `createModelGlobals`) let a script call models (the catalog, classifiers, image
  models) through the sandbox's `global` bridge, not through a tool call, so no guard sees
  them. That is spend, not a command; cloud's gate is not affected and I changed nothing
  for it.
- The guard does not list `codemode` itself; nested `bash`/`powershell` calls reach it.
- A user-set Pi `shellPath` could make `bash` run a non-POSIX shell; it is still read as
  `sh`.

## Left for later stages

- Marking a Pi recall fork in memory (Pi's child forks are separate fork sessions the
  launcher starts; nothing marks one in memory's recall log yet).
- notes' and rounds' guards on Pi, the launcher, turns' guard table and launch additions
  for Pi, and the rest named in the brief.

## Left undone

- Nothing of the two slices.

## Before the local checks

- Run `moxi-dev check --only renames` after any edit of guards.py's `__all__`.
- The moxi-dev `_wmi` deptry finding is this sandbox's, not this stage's.
- Sandbox: git 2.43, no system bus or IPv6; none of the runs above failed for these.
