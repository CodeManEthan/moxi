# B12 build: Muse's hooks and rules (cloud session)

Branch `claude/cloud-build-leh-b12`, base `c8606453674171f77c2b6a291c7bbf4991dbc972`. Two of five slices are built. The build stopped after slice 2 by the brief's stop: my context had reached the 150k mark, and slice 3 works in a different area (the entries, `hook_files`, the doctor and teardown).

## Slice 1. The calls and the reach

Commit `20c65d7b` (loadout: Muse's hook calls in a table, and what a hook reaches there).

What it built:
- `hook_calls.py` (new) holds what Grok and Muse share: `Call`, `matcher_names`, `MCP`, `TOOL_EVENTS`, `EVENT_FIELDS` (Claude's fields) and `NO_MATCHER`. `grok_calls` imports these names again, so its callers and tests still find them there. Nothing Grok does changes. `matchers`, `hook_files` and `hook_reach` now take the shared names from `hook_calls`.
- `muse_calls.py` (new) is Muse's table, beside Grok's and of the same kind. For each tool it gives Claude's name and the fields in Claude's terms, using only what the facts show:
  - `path` becomes `file_path`, and `find`/`replace` become `old_string`/`new_string`.
  - `edits` marks an edit with several parts.
  - `search` is `Grep`, and its `paths` and `glob` lists become single values only where a list holds one.
  - The shell's `workdir` is the call's folder. It is not a field, and the `\\?\` prefix is taken off it.
  - `timeout_ms` becomes `timeout`.
  - `claude_only` lists Claude's fields that Muse has no name for (`run_in_background`, `replace_all`).
  - `subagent_spawn` is `Agent`, `read_skill` is `Skill` and `monitor` is `Monitor`, each with its gap. A tool with no Claude name keeps its own.
  - It also holds the events with their gaps, `OFF_EVENTS` (`Notification`), the shown values (`SessionStart` startup and compact, `SessionEnd` other, compaction `auto`) and `hard` → `auto`.
  - It holds the reviewer tool, `NO_HOOK` (`write_todos`), the shells by system, the UUID shape for `subagent_id`, and `mcp_names`, which tries both spellings of a server name.
- `hook_reach._muse`:
  - On Linux and macOS, `Bash`, `Read`, `Write` and `Edit` read `ok` on PreToolUse.
  - These read `partly`: `Grep` (lists), MCP (`mcp_server` and `-`/`_`), `WebFetch` (no prompt), `WebSearch` (no domain lists), `Agent`, `Skill`, `Monitor` and the subagent tools.
  - `TodoWrite` alone is `off`; with other names it is `partly`.
  - On Windows, a hook on `Bash` is `partly` ("Muse sends PowerShell commands to the hook"), and the other tools are the same as on Linux.
  - Events follow section 8's Muse column. `Notification` is `off`. A `SubagentStart`/`SubagentStop` hook with a matcher is `off`.
  - A reason has at most two sentences and points to "Muse's manifest hooks" in the README for the rest.
  - The Muse row in `takes` gains `events` and `event_values`. Its hook `Kind` still reads `off` ("loadout doesn't place hooks for Muse yet") until slice 3 places hooks, so no row reads `ok` without a placement.

Tests:
- `test_hook_reach.py` gains the Muse cases: the shell and file tools, each `partly` tool, `TodoWrite`, Windows, 16 event cases, the reason length and a pattern it can't read.
- `test_hook_runner.py`'s module list changed, because `hook_calls` is now loaded.
- `test_hook_reach`, `test_takes`, `test_hook_runner` and `test_matchers`: 469 passed. With the slice alone, the reach, takes and runner tests passed again: 395.
- The whole loadout suite ran once while slice 2 was half written. Its 2 failures came from that unfinished state; see slice 2 for the suite at the tip.
- `moxi-dev check --only names packages/loadout` and ruff are clean.

The next slice must know:
- The hook kind for Muse is still `Kind(None, ...)`. Slice 3 sets it to a writer form.
- `takes.MUSE_TOOLS` (the agent tools) is not the hook table. The reach reads `muse_calls` alone.

## Slice 2. The runner

Commit `4b549517` (loadout: the hook runner takes Muse's calls).

What it built, in `hook_runner.py`. It is called as `moxi-loadout-hook muse <table> <hook>`, with the hook's line under the table's `muse` key, apart from Grok's `hooks`. An optional `muse_servers` map gives the Claude spelling of server names.
- `submit_reminder_decision` passes before the table is read.
- The table argument is either an absolute path or base64url (UTF-8, without `=`) of one. The runner decodes the second, so the Windows form can carry any path.
- The session folder is the input's `cwd`, with the long-path prefix taken off. A shell or `monitor` call runs the hook in its `workdir`, with `cwd` set to that folder. `CLAUDE_PROJECT_DIR` is the session folder, and the runner adds no other variable. `MUSE_*` passes as Muse gave it.
- Every call is translated. Grok's way through for Claude's own input is never taken for a call named `muse`.
- Matchers are checked by Claude's rule on Claude's names. On Windows, `powershell` counts for `Bash` and `PowerShell`. For MCP, both spellings are tried.
- Answers:
  - An `ask`, with or without a changed input, is passed on only when `permission_mode` is `default`. Otherwise it becomes a `deny` with the hook's reason and one sentence on why.
  - `defer` becomes a `deny`.
  - `continue: false` becomes a `deny` before a call and a `block` at a prompt. At other events it is passed on.
  - `allow` with context drops the `allow`.
  - Exit 2 is a refusal, and its stderr is kept whole.
  - A `deny` with exit 1 gives no answer, as in Claude, and the runner exits 0.
- A changed input goes back whole under Muse's names, laid over the call's own fields. Unchanged fields keep Muse's own values, so a relative path stays relative. A change to a field in `claude_only` refuses the call. When nothing changed, the call is not rewritten.
- An edit with several parts:
  - It is asked about once per part, and one refusal refuses the whole edit.
  - A changed part goes back to its own place, and a part changed to another file refuses the call.
  - If an earlier part limited the call and a later part times out or fails, the call is refused.
- A lone half of a surrogate pair in a reason becomes U+FFFD. In a changed input it refuses the call.
- The subagent events skip Muse's reviewers (a `subagent_id` without a UUID's shape) and set `agent_id`. `PreCompact`/`PostCompact` give `trigger: hard` as `auto`.
- Any other fault lets the call go on, with one stderr line and exit 1.
- Loading: `hook_runner` now imports only `hook_calls` at the top. A Grok call loads `grok_calls`, and a Muse call loads `muse_calls` and never Grok's table. `hook_values` and `hook_selectors` take the harness's events, Grok's by default.

Cost. I measured the medians of 15 starts on this sandbox while the loadout suite ran beside them, so these figures are high: `/bin/true` takes 4 ms, `python -c pass` 16 ms, and the runner in Muse's form with an empty hook 26 ms. The runner adds about 10 ms over a bare Python start.

Tests:
- `test_muse_runner.py` (new) drives the real console script. It is copied into a path with spaces and non-ASCII letters, and the table and call folder have such names too. It covers:
  - each of Muse's tools with the facts' inputs, and each changed field there and back;
  - the reach against the runner: an `ok` row has Claude's name and Claude's fields alone, values included;
  - every PreToolUse answer, under `default`, `bypassPermissions`, `plan` and no mode;
  - answers at UserPromptSubmit, PostToolUse, SessionStart and Stop;
  - the reviewer tool with no table, reviewer and real subagent ids, and `hard` → `auto`;
  - an encoded table path, half an emoji in a reason and in an input, and a child left holding the pipes;
  - a timeout on the second part of an edit, a faulting call, and the module list.
- `test_hook_runner.py`: importing `main` loads `hook_calls` and `hook_runner`, and a new test runs a Grok call and finds `grok_calls` loaded. Grok's other tests are unchanged.
- Whole loadout suite at this tip, without browser tests: **2769 passed, 4 skipped** (111 s, `-n 2`).
- The timed tests (time limit, child, fault, module list) ran 5 times at `-n 2` and passed all 5.
- Names check and ruff are clean.

The next slice must know:
- The table layout is `{"hooks": {...Grok's...}, "muse": {name: line}, "muse_servers": {...}, "rules": {...}}`. `_write_hooks` must keep a table that holds only `muse` or only `rules`.
- The line has the same shape as Grok's (`event`, `command`, `matcher`, `timeout`, `previous`), checked against `muse_calls.EVENTS`.
- The entry's argv is `muse <table or base64url> <hook name>`.

## Slices left

3, the entries (`settings.json`, the table's lines, status, doctor, disable, remove, uninstall), 4, the permission rules, and 5, the page's words, README and CHANGELOG with the before and after, are not started. Nothing of them is in the tree.

## Decisions

- **Muse's lines stand under a key of their own, `muse`, in the same table file** (weight: medium; it forecloses nothing). Grok's `hooks` stays as it is, so a scoped run of one harness can't touch the other's line.
- **The table argument is either a plain absolute path or base64url, on every system** (weight: low). The runner tells the two apart because an absolute path never fits base64url's letters. So the Linux and macOS entries can stay plain quoted words, and the Windows decoding is tested on Linux too.
- **`WebFetch` and `WebSearch` read `partly`** (weight: low; a live run can raise them). Muse sends only `url` and `query`, without Claude's `prompt` and domain lists. The lead's note left this "by what the facts show", and when in doubt a limit is kept.
- **`work_list`, `work_status` and `work_stop` keep their own names** (weight: low). The facts mark Claude's names for them "check", so none is guessed.
- **A shell call's hook runs in its `workdir`, with `cwd` set to that folder** (weight: medium). This follows what Grok's `Shell` does today and design point 3. `CLAUDE_PROJECT_DIR` stays the session folder.
- **A field the hook adds that Muse doesn't know is passed on, unless it is one of Claude's fields that Muse has no name for**, which refuses the call (weight: low). Muse fails a call with an unknown field, so nothing gets through either way.
- **No switch was added.**

Where the design didn't hold in the code: B5's `_answer` called `_pre_answer` with the tool, which Muse's path doesn't use. It now does that only when a tool is given, and Grok's path always gives one.

## The cloud session

- **The notes copy** was at `/home/user/moxi-notes`, beside the checkout: 736 MB and 35,328 files, excluding `.git`. I can't tell how long its clone took.
  - I read the copy's `cloud-prompt-b12.md`, `brief-b12-build-1.md` and `base-b12-1.md`.
  - From `versions/design-v14.md` I read sections 1, 2, 4, 7, 8 and 13.
  - I read `facts-hooks-muse.md` and `facts-hooks-muse-win.md` whole, `facts-win-forms.md` sections 1, 3, 4 and 7, `facts-muse.md` "Hooks" and "Permission rules", `facts-claude-hooks.md` and `fix-note-b5.md`.
  - I listed the headings of `b5-build.md`.
  - Every file I was sent to was there. I didn't reach `b3-build.md`, `live-b5.md` or `lead-notes.md`, because slices 3 to 5 weren't started.
- **What this session could not do:**
  - The rounds commands (claim, next, check, merge-target, finish, switch).
  - The test machines (mini-2, mac-1, mac1-vm) and `moxi remote run`.
  - The commit step (`moxi repo rules` and its Commit-Check trailer). I committed in the repo's style, with `[skip ci]` as the last line.
  - The skills (`commit`, `module-shaping`, `browser-tests`). Without `module-shaping`, I added only `hook_calls` and `muse_calls`, small public names beside `grok_calls` and of its kind, with `__all__` in `muse_calls`. CONTRIBUTING's naming rules held, and the names check passes.
- **Installs and workarounds**, in about 2 minutes all told:
  - `/etc/uv/uv.toml` with `native-tls`.
  - The `checker` user, with `uv` and the CA bundle.
  - `tini` from apt.
  - `uv sync`, run in the background as checker: about 3 minutes, beside the reading.
  - Two wrapper scripts in `/home/checker`, `run.sh` and `probe.sh`. They set the redirected homes and the test environment.
  - I didn't link Chromium, because no browser test was touched.
- **Times (UTC):** first command at 15:43:42, last push at about 16:05. Test and check runs took about 7 minutes of the 21-minute wall time: two whole-suite runs of about 2 minutes each, the rest short runs.
- **Tokens**, from `/root/.claude/projects/-home-user/fee62cab-6bb5-5afb-b311-94ef53e70d24.jsonl` at 16:04:04 UTC: input 103, cache read 8,077,690, cache creation 192,334, output 59,428, over 54 requests.

## Hand-in

state: left
left: slice 3, Muse's entries in settings.json and the lines in the runner's table, with status, the doctor, disable, remove and uninstall
left: slice 4, the permission rules through the runner, with turns' reader
left: slice 5, the page's words, the README and the CHANGELOG, with the before and after on a real loadout
owed: on macOS, the changed test files: uv run --locked python -m pytest -n 2 packages/loadout/tests/test_muse_runner.py packages/loadout/tests/test_hook_runner.py packages/loadout/tests/test_hook_reach.py; it passes when all pass, with the POSIX shell cases
owed: on Windows (mini-2), the same three files: uv run --locked python -m pytest -n 2 packages/loadout/tests/test_muse_runner.py packages/loadout/tests/test_hook_runner.py packages/loadout/tests/test_hook_reach.py, with a --timeout-s of 600; test_muse_runner.py has never run on Windows. It passes when all pass. On Windows a shell call is `powershell` and the guard runs by Git Bash or PowerShell, so the folder and quoting in `_python` are what could differ first
owed: browser tests: none touched; the loadout browser suite need not be run again for these two slices

Slices 1 and 2 are built, in commits `20c65d7b` and `4b549517`. Slices 3, 4 and 5 are left, and nothing of them is in the tree.

A fresh builder starts at slice 3:
- Set Muse's hook `Kind` in `takes` to a writer.
- Write the `muse` lines into the table, following the layout under slice 2.
- Make the entry strings: quoted words on POSIX, and on Windows the `cd /d` caret form with the base64url table path. `caret()` is still to be written and tested over the 16 names.
- Take Grok's assumptions apart in `entries.py` and `hook_files.py`, as listed in the lead's note.

Until slice 3 lands, Muse's hooks read `off` as before, and no Muse row reads `ok`.
