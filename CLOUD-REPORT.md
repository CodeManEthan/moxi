effort: high

# Report: one reading of what a harness has saved about asking

Start commit: `1afbf46ad78a2779ab75ac8dcc86e404dcb077c9` (merge of `memory-list`, 2026-12-25).
None of this was there at the start: no `saved_asking`, `SavedReading`, `SavedValue` or
`SavedRule` anywhere. Everything below is new in the build commit.

## First: the one point built differently from the letter of the text

"The tests that hold its rows now pass unchanged" and "everything the doctor's code no
longer needs goes" meet in `tests/test_doctor_asking.py`. The folder lookup
`_opencode_dirs` moved with the rest of the reading into `saved_asking.py`, and two tests
used it by name: one reads `doctor._opencode_dirs(env)["managed"]`, one monkeypatches
`doctor._opencode_dirs`. Both now name `saved_asking._opencode_dirs`; what they assert and
the row texts they hold are the same. The file also gains an autouse fixture that points
Claude Code's managed folders into the test's tmp, since the doctor now reads them and the
tests must not read the machine's `/etc/claude-code`. No other line of an existing doctor
test changed, and every one of them passes. Keeping `_opencode_dirs` in doctor.py instead
would have had the new reader import the doctor (and its whole import chain), or a second
copy of the lookup there.

## What was built, file by file

- `packages/launcher/src/moxi_launcher/saved_asking.py` (new): `saved_asking(harness, cwd,
  env) -> SavedReading`, with the frozen `SavedReading`, `SavedValue`, `SavedRule`, and two
  more frozen types the answer needs: `SavedUnread` (file, reason, `key`: None for the
  whole file, else the dotted key where something other than a table stands, `""` for the
  top) and `SavedFile` (file, source, `is_there`, and `harness`, the harness whose file it
  is: `claude` for the Claude Code file Grok reads). The places of the files
  (`_in_own_dir`, `_muse_settings`, `_opencode_dirs`), the JSON-with-comments reader
  (`_jsonc_loads`) and the reading itself moved here from doctor.py. Per harness:
  - Claude Code: managed sources (macOS plists, `managed-settings.d` drop-ins, the managed
    file), `cwd/.claude/settings.local.json` (`local`), `cwd/.claude/settings.json`
    (`project`), the user's `settings.json` via `moxi.harnesses.own_dir`
    (`CLAUDE_CONFIG_DIR`). `permissions.defaultMode` -> `mode`, `sandbox.enabled` ->
    `sandbox`; `permissions.ask/deny/allow` -> rules from every source, `Tool(pattern)`
    split, other shapes whole as the tool.
  - Codex: `.codex/config.toml` from `cwd` up to the repository's top (nearest `.git`
    folder or file), nearest first, only when `codex_trust.level_of` on the person's
    `projects` table says `trusted`; then the person's `config.toml`. Keys and kinds as
    asked; the weightiest file's `profile` puts `profiles.<name>.<key>` values first.
  - Grok: `ui.permission_mode`, `ui.yolo`, `ui.approval_mode`, then Claude Code's
    `permissions.defaultMode` in the user's `settings.json`, as the doctor reads them.
  - Muse: `permissions.default_profile`; `known` false on macOS.
  - OpenCode: the doctor's files plus `opencode.json`/`.jsonc` in `cwd` and each folder up
    to the repository's top and in their `.opencode` folders. `permission` (word or table,
    tool to word or pattern table) and `agent.<name>.permission` as rules, `tools.<t> =
    false` (the file's and an agent's) as `deny`; `permission` whole as a `mode` value.
    Markdown agents are not read (said in the docstring).
  - What can't be read: a file not there is no problem (FileNotFoundError, as the doctor
    had it); a file that can't be read, decoded or parsed, a non-table where a table
    belongs, a non-list where a rule list belongs, a non-text rule, an action word that
    isn't ask/deny/allow, a profile name that isn't text: each in `unread`, everything else
    still read. Never raises for disk or `env` (no home: the file is passed over).
- `packages/launcher/src/moxi_launcher/doctor.py`: `asking_row` takes its values from
  `saved_asking(harness, None, env)` and opens no file. `SavedAsking` lost `place`, `load`
  and `also_in` (now `each_file`, and `administered`, the sources the administrator keeps:
  `("managed",)` for Claude Code); `SavedSetting` lost `place` and `load` (now `harness`,
  for Grok's read of Claude Code's file, and `each_file`). Its tables of what warns, what
  asks, how to put back and its sentences stay. Claude Code's managed `defaultMode` now
  counts before the user's and names the managed file; its fix ends "; the file is the
  administrator's to change". A managed file that can't be read gives today's unreadable
  row. Removed: the place helpers, `_JSONC`/`_jsonc_loads`, and the unused imports `re`,
  `tomllib`, `Callable`, `replace`, `paths`. Module text updated where it describes this.
- `packages/launcher/src/moxi_launcher/compose/claude_sandbox.py`: split
  `managed_files(path)` (a managed path's files, the drop-in folder listed in name order,
  with the listing error) and `parse_plist(data)` out of `_managed` and `_plist`; both
  readers use them. `read_sources` and its problem texts behave as before (its tests pass
  unchanged). Module text says so.
- `packages/launcher/src/moxi_launcher/api.py`: `saved_asking(harness, cwd, env)`
  (interface 18), imported late; `SavedReading`, `SavedRule`, `SavedValue` in `__all__`,
  served by a module `__getattr__` so `import moxi_launcher.api` loads neither
  `saved_asking` nor `compose.claude_sandbox` (it loaded neither before); the three under
  `TYPE_CHECKING` too. Module text: a line in the list and a short paragraph.
- `packages/launcher/src/moxi_launcher/module.py`: interface 18 with its comment.
- `packages/launcher/README.md` ("What a harness has saved"): the Claude Code row names the
  managed settings; a managed value counts first and is the administrator's to put back;
  one paragraph on `moxi_launcher.api.saved_asking` with a project's files.
- `packages/launcher/CHANGELOG.md`: one entry under Unreleased.

No other package changed. `.refs-allow` wasn't needed (refs pass). `tests/test_contract.py`
didn't need a change: the interface set is pinned in `tests/test_module.py` and
`tests/test_kind.py`.

## Tests added or changed

Changed (claims kept; only what this work made untrue):
- `tests/test_doctor_asking.py`: the two `_opencode_dirs` references and the managed-folder
  fence above. Added six tests (below).
- `tests/test_module.py`: the pinned interface set gains 18;
  `..._on_interface_13_and_not_18` and `..._on_interface_15_and_not_18` are now `..._not_19`
  and load interface 19 (the claim "the next number isn't offered" stays).
- `tests/test_kind.py`: the pinned set gains 18; interface 19 (was 18) loads `broken`.

Added, `tests/test_saved_asking.py` (59 tests; the file can't import at the start commit):
- Claude: a mode in managed, local, project and user files gives four values in that
  order; a drop-in weighs over the managed file, the later drop-in first; `ask`, `deny`,
  `allow` from two files stand together with their files, `Bash(moxi comms:*)` splits,
  `mcp__notes__read(x` stays whole; the project's `sandbox.enabled`; a drop-in "folder"
  that can't be listed is in `unread`, the user's value still read.
- Codex: a trusted project's file comes before the user's (kinds sandbox, network,
  approval); untrusted and no-entry projects aren't read, listed or `unread` even when
  broken; a selected profile's `sandbox_mode` and `network_access` come before the file's
  own; `default_permissions` before `sandbox_mode`; from the repository's top down to a
  subfolder, nearest first, nothing above the top; a git worktree of a trusted repository.
- OpenCode: a table, a pattern table, an agent's permission and old `tools`, comments and
  trailing commas, in one file; a word as one rule for `*`; the project file above `cwd`,
  a `.opencode` folder, the named file, the administrator's and the user's, in weight
  order, nothing above the repository's top.
- For each harness: one broken file among good ones (path and reason in `unread`, every
  good file's values there); a byte order mark reads; a folder in a file's place; a file
  without read rights (skipped on Windows and as root); something else where a table or a
  word belongs (nine shapes) gives `unread` and no exception; `cwd` None, a missing `cwd`,
  an `env` with no home (the core's home lookup made to find none): an answer; a snapshot
  of home, project and managed folders (bytes, mode, mtime) is the same after the reading
  and the doctor's row.
- A value of a type the harness wouldn't take stands as it is; a file named twice is read
  once; Muse on macOS and an unknown harness are `known` false.
- API: interface 18 loads, the four names are in `__all__` and are the module's; importing
  `moxi_launcher.api` in a fresh process loads neither `saved_asking` nor
  `compose.claude_sandbox`.

Added to `tests/test_doctor_asking.py`: a managed `defaultMode` counts before the user's,
names its file, and its fix says the administrator's (red at start); a managed file without
the key isn't named (passes at start: same text); a managed file that doesn't parse gives
the row a user's file gives (red at start); a project's permissive files (`.claude`, a
trusted `.codex`, `opencode.json`, `.opencode`) change no row with the cwd in the project
(passes at start: claims nothing new); for each harness the doctor's row names a value that
stands in the function's answer (red at start); `acceptEdits` with a saved `ask` rule on
the shell: the doctor warns as today and the function gives both (red at start). Checked
by running a copy of this file without the new import against the start sources: those
six red, the rest (every existing test) green.

## Runs

All under umask 022, as an ordinary user, `UV_PYTHON=3.12`, from `packages/launcher`.
- Touched files as I went: `test_doctor_asking.py`, `test_claude_sandbox.py`,
  `test_doctor.py`, `test_saved_asking.py`, `test_module.py`, `test_kind.py`,
  `test_contract.py`, `test_keep_sorted.py`, `test_seat_sandbox.py`: last run 297 passed.
- Whole launcher suite, 234 files in 16 parts of 15, `-n 4`: 13,565 passed, 9 skipped,
  0 failed, 0 errors; about 462 s of wall time summed over the parts. The package's own
  `addopts` deselects the `browser`, `slow`, `build` and `live` tiers, so the part of 15
  browser-only files ran no test; none was run separately.
- Five times under `-n 2`, the test that starts a process (the fresh-process import check)
  with the interface-18 test: 2 passed each time (1.0 to 1.4 s).
- The doctor's rows, start against build: a script wrote 174 cases of saved files (every
  warn/ask value, odd values, broken, BOM, undecodable, a folder in place, no read rights,
  shapes, Codex profiles and network keys, Grok with Claude Code's file, OpenCode in each of
  its seven places and two at once) and printed each `asking.<harness>` row on `linux` and
  `win32`: all 348 rows the same to the character, none raising.
- `uv run --locked moxi-dev check --static` (repo root): exit 0; tags, refs, names, ruff,
  release, pronouns, machine, times, reads, starts all pass. After the last edit (two
  `TYPE_CHECKING` imports in api.py) `--only names`, `--only ruff` and `--only refs` on
  packages/launcher: exit 0.
- `uv run --locked moxi-dev check --only lint`: exit 1, only for the known deptry `_wmi`
  finding in `packages/moxi-dev/tests/test_kit.py`; launcher's contracts kept and its
  dependencies clean.

Failures: none of mine. Sandbox notes: git refused the checkout as root until
`safe.directory` was set; uv rebuilds the workspace packages on each run after a
`chown`, which only costs time.

## Choices (open points, each minor unless said)

1. `unread` and `files` hold small frozen types, `SavedUnread` and `SavedFile`, with a
   little more than "path and reason" and "whether it is there": a key for a part not
   read, a source and the owning harness. The doctor needs them to say exactly what it
   said before (which file is its own, which key's table broke). Forecloses nothing.
2. `files` is in the order looked for: for Claude Code, Codex, Grok and Muse that is the
   order of weight; for OpenCode it is the doctor's order for the person's and the
   administrator's files (its "not there, nor ..." text is held by a test), then the
   project's by weight. `values` and `rules` are always by weight.
3. Weights inside a tier, which the text left open: Claude Code's managed sources go the
   user's macOS plist, the device plist, drop-ins in reverse name order, then
   `managed-settings.json`. OpenCode: administrator's, project `.opencode` folders nearest
   first, project folders nearest first, `OPENCODE_CONFIG`, then the person's
   (`OPENCODE_CONFIG_DIR`, `~/.opencode`, then `opencode.jsonc`, `opencode.json`,
   `config.json` under the XDG folder); in a folder `opencode.json` before `.jsonc`. No
   OpenCode documentation is in reach in this checkout, so the order given in the text
   stands, with the person's `.opencode` folders counted among the person's files. Minor,
   but comms will read the order: worth a check against OpenCode 1.19.5 before it relies
   on which of two disagreeing files wins.
4. Codex profile: the weightiest file that sets `profile` picks it; all profile values
   (each key in order, nearest file first) come before all of the files' own. A
   non-text `profile` selects none and is in `unread`.
5. Outside a repository the project is `cwd` alone, for Codex and OpenCode. The walk goes
   up from `cwd` as given (absolute, not canonical); trust is Codex's own lookup, which
   tries the canonical path too.
6. Claude Code: the server-managed cache (`remote-settings.json`) and the user's
   `settings.local.json` in the harness home are not read (not among the four sources
   asked for); no managed source on Windows, as `managed_paths` has none there. On macOS
   the per-user plist is the account `USER` (else `LOGNAME`) names in `env`.
7. In a Claude Code file the rules go ask, deny, allow, in their list order.
8. OpenCode agents' own old `tools` tables are read as `deny` rules too, with the agent.
9. "Not there" is FileNotFoundError only, as the doctor had it: a folder or file standing
   where a parent folder belongs (NotADirectoryError) is `unread`, as it was a warning.
10. The doctor gets one new sentence, only where it raised before: when nothing places
    the home folder at all, "...'s saved settings have no place: nothing places the home
    folder, so whether it still asks is not known" (warn).
11. Codex trust is the lookup's `trusted` only: a project with no entry is not read, even
    though a Moxi launch with no entry passes `trusted` for that launch. That is the
    launch's own flag, which the caller holds against the reading.

No restriction or capability was dropped. No interface number other than the launcher's
18 changed. Nothing in comms or any other package was touched.

## Deploy steps and notes for the lead

- No config, settings or store migration.
- On a machine with Claude Code managed settings (`/etc/claude-code/managed-settings.json`,
  its `.d` folder, or on macOS the managed preferences), `moxi doctor`'s
  `asking.claude` row now reads them; a managed `permissions.defaultMode` changes the row.
- Windows and macOS runs of `tests/test_saved_asking.py` and `tests/test_doctor_asking.py`
  are still to do, and no reading was held against a real harness.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
1afbf46ad78a2779ab75ac8dcc86e404dcb077c9 .` over both commits and the tree: exit 0, no
findings printed (its only other output is uv's build lines). My own read of
`git diff 1afbf46ad78a..HEAD`: no home path, machine name, user name, token or key; the
only pattern hits are Muse's `:ask-me` profile name.
