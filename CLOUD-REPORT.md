# Cloud report: turns' Pi extension placement and Pi launch additions

## Start

- Branch `claude/cloud-pi-b11-turns-setup`, fetched and checked out; `git rev-parse HEAD`
  gave `880dfded6afb37f0c2dc038c9c0a79c353478e37`, the expected start commit.
- Build commits, fast-forward on top of it:
  - `754a175aa` turns: place the Pi extension in Pi's global extensions folder (first slice)
  - `720e48d60` turns: Pi's launch additions and the MCP server names a launch registers (second slice)
  - then this report, `cloud report [skip ci]`, to be dropped.

## First slice: the placement (`754a175aa`)

- `packages/moxi/src/moxi/_guard_impl.py`: `_resolvers` yields "Pi's agent folder" (group
  HARNESS) after OpenCode's lines. Its path is `paths._own_dir(row["own_dir_env"],
  row["own_dir"], env)` over the core's shipped `pi` row (new helper `_shipped_row`, which
  reads `_harness_rows.ROWS` the way `paths.claude_home` does, so the guard reads no config
  and adds no new literal). It is `PI_CODING_AGENT_DIR` when set and not empty, else `~/.pi/agent`
  under the home. Its variable callback names `PI_CODING_AGENT_DIR` when set, else the
  home variable. The refusal fix text now lists `CLAUDE_CONFIG_DIR, CODEX_HOME,
  PI_CODING_AGENT_DIR`.
- `packages/moxi/tests/test_unfenced.py`: Pi's agent folder added to the home-alone
  default test, the own-variable table, and both Windows place tests. New
  `test_a_write_under_pi_s_agent_dir_is_refused[True|False]` (POSIX): a child with a
  stand-in account writes through `moxi.files.atomic_write` under Pi's agent folder, by
  variable and by default, and is refused with place "Pi's agent folder", and the file
  is unchanged. Harness homes are guarded only with Moxi code on the stack, so the
  child writes through `moxi.files` (a plain `write_text` passes, for Codex too).
  `DROPPED_PREFIXES` gains `PI_CODING_AGENT_DIR` so a child doesn't inherit the fence's
  value. Without the `_guard_impl` change the four tests fail. I checked this by stashing it.
- `src/moxi_turns/plugin_place.py` (new), the half both placements share:
  `read_bytes`, `read_json` (None when it doesn't read), `write_settings_file` (indented
  JSON, mode 0o644, `files.atomic_write`), `write_pair` (makes the folder with parents,
  writes the code file and the settings file each only when bytes or JSON differ, returns
  whether it wrote; takes an optional `write_settings` callback so OpenCode keeps writing
  through its public `write_settings`), `remove_pair` (unlinks the named files; with
  `drop_empty_dir`, removes the folder only when empty, keeping it when it holds anything),
  and `settings_checks` (fail: settings don't read, or `key` isn't a non-empty list of
  strings, or with `absolute` its first word isn't absolute; fail: the command isn't a
  file; warn: another environment's command, compared with a `here()` callback; warn:
  another record of the last guard table). The wording takes the noun ("ping" /
  "endpoint command") and what the harness does then.
- `opencode_plugin.py` uses it. `write_settings`, `place`, `remove` and the settings part
  of `row` go through `plugin_place`. `_read_bytes` and `_read_json` are gone, and the
  ping's here-check is `_ping_here`. The activation checks (`_opencode_activation`,
  `_node_loadability`, `_activation_state` and the failure parsers) stay OpenCode's own.
  Every public name, line and row word is the same, and the row's check order is unchanged
  (activation, bytes, settings, then warns with the unconfirmed one first). It still calls
  `shutil.which`, `subprocess.run` and `opencode.resolve_binary` through their modules.
  `test_opencode_plugin.py` passes unchanged. The module docstring gains one paragraph on
  the split.
- `src/moxi_turns/pi_setup.py` (new): `installed(env)` (`shutil.which("pi",
  path=env.get("PATH", os.defpath))`), `extension_dir(env)` (`moxi.harnesses.own_dir("pi",
  env) / "extensions" / "moxi-turns"`, LookupError passed up), `placed_settings(env)`,
  `is_placed`, `place` (index.ts byte-equal to `pi_endpoint.extension_path()`,
  `moxi-turns-pi.json` = `{"endpoint": [str(claude_setup.endpoint_command(env))],
  "guards_seen": ..., "hook_results": str(hookresults.harness_dir("pi", env))}`, and one
  line, "placed the Pi extension in <dir>" or "the Pi extension is in place in <dir>".
  It raises OSError, LookupError, or `claude_setup.SetupError` when there's no command),
  `remove` (two files, then the folder only when empty; `[]` with nothing placed or
  no home), `row`, `rows` (the list form `ADAPTER_ROWS` needs), `SKIPPED`, `NOT_INSTALLED`,
  `ROW = "Pi placed extension"`, `EXTENSION_SUBDIR`, `PLACED_FILE`.
- `harness_setup.py`: `_pi_step()` runs after `_opencode_step()`. It catches OSError,
  LookupError and `claude_setup.SetupError`, says why on stderr ("Pi runs every call
  unguarded until it is placed; fix that and run moxi install turns again"), and fails the
  step. `teardown()` removes Pi's folder after OpenCode's plugin and before Claude's
  teardown, and stops with the `--skip-teardown` hint on OSError. The docstring step list
  is updated.
- `doctor.py`: `ADAPTER_ROWS` gains `moxi_turns.pi_setup:rows` after `pi_endpoint:rows`, and
  `GUARD_SETUPS` gains `"pi": "moxi_turns.pi_setup"`. The docstring now names the placed
  extension and "plugin, hook, extension or runner rows".
- `hookresults.py`: `HARNESSES = ("opencode", "pi")`. The docstring says Pi's directory
  is named in the placed extension's settings and nothing writes records there.
- Tests: `tests/test_pi_setup.py` (new, 28 tests), `tests/test_hookresults.py` (new, 3),
  and `tests/test_doctor.py` (fixtures `harnesses_here` and `no_harnesses` patch
  `pi_setup.installed` True/False; the not-installed test also checks Pi's row is off and
  no `Pi*` row fails; two new tests: the placement row comes after `Pi` among
  `doctor.check()`'s rows and `GUARD_SETUPS` holds Pi; with Pi not installed the row is
  `off` with its exact words and `_absent()` names Pi).

## Second slice: launch additions and docs (`720e48d60`)

- `additions.py`:
  - `HARNESSES` gains `"pi"`, last. New constants `PI_MCP_ENV = "MOXI_TURNS_PI_MCP"` and
    `PI_NO_RULES`.
  - The Pi branch of `launch_additions` gives argv `("-e", str(extension_path()))` first.
    `TurnsError` "the Pi extension cannot be loaded: <path> does not exist" is raised when
    the file is missing. `MOXI_TURNS_ENDPOINT` comes from `claude_setup.endpoint_command()`
    read from this process. `SetupError` becomes `TurnsError` "the Pi extension has no
    endpoint command: ...", and Claude's message is unchanged. `MOXI_TURNS_GUARDS_SEEN`
    is `guards.seen.record_path()`. `MOXI_TURNS_COMMANDS` is set as for every harness.
    No options.
  - Servers: `_entry("pi")` = `{"url", "token_env"}`. `_place` now returns
    (argv, env, options), and for Pi gives `{PI_MCP_ENV: json.dumps(servers,
    separators=(",",":"), sort_keys=True)}`, only when a server goes in. The `refuse`
    fragment now carries that env as well.
  - Pi rules: `render` on harness `pi` with Pi rules returns the servers and a `note`
    (new `_Rendered.note`), not a skip. `launch_additions` adds "additions of <module>: Pi
    has no permission system, so turns gives Pi no tool rule; its N Pi tool rule(s) are
    left out". A malformed rule still refuses the whole contribution (via
    `_check_permissions`, which now accepts `pi` as a harness key).
  - Doctor `rows()` asks about Pi too. Pi's left-out rules are appended to the
    `additions <module>` row's detail as "; pi: ..." and change no state (a note, not a warn).
  - `mcp_server_names(harness, *, cwd, env)` asks each contributor with no session id and
    skips skipped contributions. A left-out server is never rendered, so it is never named.
    A contested name follows `_taken`, like `launch_additions`. It raises `ValueError` for
    an unknown harness. It is in additions' `__all__` (with `PI_MCP_ENV`).
  - The module docstring (who calls for Pi, what turns adds for Pi, tool_permissions and
    mcp_servers per harness) and `launch_additions`'s docstring are updated.
- `__init__.py`: `mcp_server_names` is in `_WHERE` (additions) and `__all__`, beside
  `launch_additions`, and in the API list of the docstring.
- `README.md`: after the `--plugin-dir` paragraph, one paragraph on Pi's `-e`,
  `MOXI_TURNS_ENDPOINT`, `MOXI_TURNS_GUARDS_SEEN`, `MOXI_TURNS_PI_MCP` (shape, variable
  not value), Pi rules and `mcp_server_names`. Then one paragraph on the placement:
  where, when skipped, removal, the doctor row and `--no-extensions`. No existing line
  is changed, and the "experimental" Pi paragraph is left as it was.
- `CHANGELOG.md`: three new bullets at the top of "## Unreleased". No version bump (0.2.11).
- `tests/test_additions.py`: the cross-harness parametrizations now include `pi` (commands,
  no-token server, absent variable, the presence-only renderer, the value in no argv,
  variable, option or file, the earlier-module and module-owned name loops, and a bad rule
  refusing on a Pi launch). Two pinned doctor details now read "claude, codex, opencode,
  pi" because the doctor asks about Pi now. New Pi tests: argv `-e` first with the endpoint
  and record in env and nothing written; the package's real extension path; a read-only
  install (POSIX, non-root); the endpoint read from this process, not the launch env, and
  the configured command; no endpoint script raises; a missing extension raises; servers
  in one sorted compact variable naming the variable; no variable without a server; Pi
  rules left out with a note while servers and commands go in; other harnesses' rules
  add no note; a malformed Pi rule refuses; the doctor row notes the skip; the refuse
  fragment carries the variable; `for_host("pi")` is refused. Reader tests: every name
  with its module, several from one module, `mymod` serving `mymod-tools`; skipped and
  left-out servers not named; a contested name goes to the launch's choice; asks with
  no session id; ValueError; exported.
- Three test lines from the first slice (`test_unfenced.py`, `test_pi_setup.py`) were
  changed in this commit to build their environments without a `"HOME"` string literal.
  `moxi-dev check`'s renames step refuses such a literal on a new line, and existing ones
  carry keep rows in `packages/moxi-dev/renames.tsv`, which is outside this stage.

## Tests and runs

All test runs ran as user `builder`, with `UV_PYTHON=3.12`, `-n 4`, in place.

| Run | Result | Wall |
|---|---|---|
| turns, after the first slice | 3286 passed, 8 skipped, 0 failed, 0 errors | 159.6 s |
| core (packages/moxi), after the first slice | 5642 passed, 169 skipped, 2 failed, 0 errors | 79.9 s |
| turns, final | 3313 passed, 8 skipped, 0 failed, 0 errors | 142.7 s |
| core, final | 5642 passed, 169 skipped, 2 failed, 0 errors | 73.1 s |

- No split was needed.
- `tests/test_pi_extension.py` ran, with Node 22 from `/opt/node22/bin`: 37 passed.
- The turns skips are no zsh or pwsh, Windows-only, no Codex program, and no OpenCode on PATH.
- `test_opencode_plugin.py`, `test_claude_setup.py` and `test_codex_user.py` pass with no
  change.
- The two core failures, `test_units_systemd.py::test_systemd_analyze_verifies_every_generated_file`
  and `::test_systemd_analyze_reads_the_path_line`, come from the sandbox: "Failed to
  connect to system bus". They fail the same way on the start commit, checked in a
  scratch worktree of 880dfded6 (2 failed, 183 passed), which I then removed.
- Five-times runs under `-n 2` of the new tests that start a process: the core's
  `-k pi_s_agent` passed 2 of 2 each time, and `test_pi_setup.py` passed 28 of 28 each time.
  No new test waits on time or a socket.

## Static steps

All static steps ran as root from the repo root.

- `moxi-dev check --static`, final tree: exit 0. tags, refs, names, ruff, renames,
  release, pronouns, machine, times and reads all pass. On the first full run, renames
  failed on three new `"HOME"` literals of mine. I fixed them (see above) before
  committing the second slice.
- `moxi-dev check --only lint`: exit 1. Import contracts: 3 kept, 0 broken. deptry is
  clean for every package but moxi-dev: `packages/moxi-dev/tests/test_kit.py:820: DEP001
  '_wmi' imported but missing from the dependency definitions`. That file isn't touched by
  this build. `_wmi` is a Windows-only stdlib module, and this sandbox's known deptry/_wmi
  gap is the cause. Pre-existing, not fixed.

## Scan

- First run, `moxi publishing scan --ci --rev HEAD --from 880dfded6… .`: **exit 3**,
  with two hits of the scan's `session-link` rule, one per build commit message: the
  Claude session trailer line I had put in both. The provenance rules refuse that link.
- The commits weren't pushed yet, so I re-made them on the start commit with the same
  trees and messages, without that one line (`Co-Authored-By` and the final `[skip ci]`
  stay). The old ids were `e33472855` and `2fef172a1`; the new ones are `754a175aa` and
  `720e48d60`, and `git diff` between old and new heads is empty.
- Second run: **exit 0**, no output.
- My own read of the diff found no home path (only the tests' made-up `/home/someone` and
  the existing `/opt/...` examples), no machine or user name, and no token or key.

## Decisions left open (each with weight)

- **`MOXI_TURNS_GUARDS_SEEN` on Pi's launch** (minor, ruled in by the lead). With `-e`
  there's no settings file beside the package's extension, so without the variable the
  removal guard's record would be missing and count as on. It forecloses nothing.
- **`MOXI_TURNS_PI_MCP`'s shape** (major for the next stage). It is compact JSON with
  sorted keys, `{"<name>": {"url": "<url>", "token_env": "<VAR>"|null}}`, set only with at
  least one server. It is written in additions' docstring and the README. **Nothing
  reads it yet.** The extension doesn't register these servers (`pi.registerMcpServer`),
  so a Pi launch's MCP servers aren't reachable until that is built. The variable is
  turns-owned, but it isn't declared in `module.py`'s `INTERNAL_ENV`/`SESSION_ENV`
  (outside this stage's files). The lead should add it there so launchers scrub and
  stamp it.
- **Pi in `hookresults.HARNESSES`** (minor). `harness_dir("pi")` names
  `STATE/turns/hook-results/pi`, and `read("pi", ...)` is empty. The page route now
  accepts `pi` and answers no records. Nothing writes there.
- **Pi's tool rules skipped, the rest applied** (minor). A malformed rule still refuses
  the whole contribution. The doctor shows the skip as a note in the `additions <module>`
  row's detail, with no state change, because nothing is lost.
- **Removal keeps turns' folder while a person's file is in it** (minor). Only
  `index.ts` and `moxi-turns-pi.json` are removed, then the folder only when empty. Pi
  would still try to load such a folder if it held an `index.ts` of the person's own.
- **The row's name is "Pi placed extension"** (minor), distinct from `Pi extension` (the
  shipped file) and `Pi`. It parallels "claude placed copy".
- **Wording.** The settings failure ends "so a hand-typed Pi run starts no endpoint and
  only the guards' stand-in holds", from the extension's own behaviour with no
  endpoint. The missing-file row says "Pi runs hand-typed sessions without turns' guards
  (a Moxi launch still loads it with -e)". Setup's failure says "cannot place the Pi
  extension: <why>".
- `pi_setup.installed(env)` with an `env` lacking PATH searches `os.defpath`, not this
  process's PATH (minor). It forecloses nothing.
- `plugin_place.settings_checks` takes `here` as a callback so OpenCode's row asks for the
  ping only after its fail checks, as before.

## comms through the reader

The real group was checked in a fenced pytest run, not committed:
- `additions.rows()` gives `additions comms ok "adds nothing here"` and `additions memory
  ok "adds to claude, opencode"`, so there's no new warn or fail for Pi.
- `mcp_server_names("pi", cwd="/work", env={"HOME": ...})` → `{}`. Without
  `MOXI_COMMS_MCP_TOKEN`/`MOXI_COMMS_MCP_URL`, comms adds no server.
- With the pair stamped, it gives `{"comms": "comms"}`, and `launch_additions("pi", ...)`
  sets `MOXI_TURNS_PI_MCP={"comms":{"token_env":"MOXI_COMMS_MCP_TOKEN","url":"http://127.0.0.1:8450/mcp"}}`
  with no notes.

## Other notes for the lead

- **Files beyond the list:** none were changed. `tests/test_hookresults.py` didn't exist,
  so I created it. Left stale, outside scope:
  - `packages/moxi/src/moxi/paths.py`'s docstring list of what counts as real ("Codex's
    home, OpenCode's config folders, ...") doesn't name Pi's agent folder.
  - turns' `module.py` describes `MOXI_TURNS_ENDPOINT`/`MOXI_TURNS_GUARDS_SEEN` as "a
    Claude launch" only, and lacks `MOXI_TURNS_PI_MCP` (see above).
- **`tests/test_install_without_claude.py`** (not run) needs no change to pass. It checks
  each skip line with `in` and never lists the output exactly. Pi's skip line is printed
  too, and makes no `.pi` folder. Its docstring's list "(Claude Code, Codex, OpenCode)" is
  now incomplete, and a `SKIPPED_PI` assertion plus a `Pi placed extension` row `off` check
  would be natural additions.
- **Deploy step:** a person re-runs `moxi install turns` to place the extension in
  `<agent dir>/extensions/moxi-turns/`. Launches get `-e` with no install.
- **Sandbox gaps:** no system bus (the two systemd tests); deptry `_wmi`; git 2.43; tests
  ran as non-root `builder`.
- **Live proofs to run:** placement and removal on Linux, macOS and Windows; that real Pi
  1.9.0 loads `extensions/moxi-turns/index.ts` and that a `-e` copy and the global copy in
  one process leave one endpoint; the `-e` path on Windows paths.
