effort: high

# Cloud report: fleet and rounds answer turns' start count

Start commit: `27a19ac9c8319b834662a35cd20faeccfe4affe7` (the merge of
`own-sessions-start`, 2026-12-25). Branch: `claude/cloud-cost-b8-fleet-rounds`.
Build commit: `357b441336d1f37b820fdee3be093c7ba8409608`.

Nothing of this was in the start commit: neither package registered a start preview.
Every point was built; no point of the text was left as the code had it.

## What was built, file by file

- `packages/fleet/src/moxi_fleet/start.py`: `preview(request)`. `lead_fleet` in
  `request.settings` decides where present (only `True` is yes), else `is_lead(request.env)`;
  an empty env is no lead. For a lead, one `StartPart(kind="text", text=text(env or None),
  note="its role, its task paths and what is installed", if_off="it won't be told its
  role")`; else None. `StartPart` comes from `moxi.modules.load("turns",
  interface=TURNS_INTERFACE)` (16) inside the call; not ok gives None. The module imports
  nothing new at its import. Module text says all this.
- `packages/fleet/pyproject.toml`: the entry `fleet = "moxi_fleet.start:preview"` in
  `moxi.turns.start_previews`; a comment line on the turns dependency (needs interface
  16; an older turns never asks). No floor or dependency changed.
- `packages/fleet/README.md`: a paragraph in "The text and its size" (turns' start count
  asks for this text before a launch, and for whom); "Dependencies": turns' `StartPart` is
  the one exception to "never its library".
- `packages/fleet/CHANGELOG.md`: one entry under Unreleased.
- `packages/rounds/src/moxi_rounds/start_preview.py` (new, stdlib only at import):
  `preview(request)` gives the lines part and the skill part, or None.
  - Lines: `target == "headless"` gives none; the name is `request.name` where given and
    `modules.available("comms")`, else `COMMS_NAME_ENV` of the env; `start_lines.key_of`
    takes the scope off and checks the shape as `_key` does; `start_lines.listed(env)` must
    hold rounds, else no read starts. Then `start_lines.preview(key, started=...)`, the
    bound counted from the preview's first line. Part: `kind="text"`, the lines joined with
    `"\n"` as `listener.start` joins them, note `the rounds it leads` or, for the tender
    whose lines hold no round, `what the queue needs from it`; `if_off="it won't be told
    where its rounds stand"`.
  - Skill: `skills` setting non-empty and without `moxi-rounds` gives none; the file is
    `moxi-rounds/SKILL.md` in the harness row's skills folder of
    `moxi.place.harnesses(env=env)`, and for `opencode` also `paths.home(env)/.claude/skills`
    unless `OPENCODE_DISABLE_CLAUDE_CODE`, `..._CLAUDE_CODE_SKILLS` or
    `..._EXTERNAL_SKILLS` is `1`/`true`. Its line is `- <name>: <description>` from the
    placed file's front matter (`skill_line`); a file that can't be read or has no name or
    description raises. Note `a skill's name and line`, `if_off` empty.
  - An empty `request.env` is `os.environ`.
- `packages/rounds/src/moxi_rounds/start_lines.py`:
  - `_Reading` takes `key=` (keyword-only); with it the reads are a preview's: the key is
    given, `_skipped` is not called (skipped is False), the seat is `_seat_of(key, None,
    tender=...)` (the last day), `_next_lines` is not run, the index read calls
    `_rounds_of` (which raises) in place of `_led` (which logs and gives none), and
    `_guarded` keeps a failure as `raised` with no log line.
  - `lines()` and the new `preview()` share `_wait` (the thread, the bound, the margin).
    `preview` raises `Late` when the reads are still running at the bound, re-raises a
    kept failure, else gives `(_compose(got), _queue_only(got))`.
  - `_seat` is split: its handoff read, then `_seat_of(key, written, *, tender)`.
  - `_led` is split: `_led` wraps `_rounds_of` with its old handler and log line.
  - `_key` calls the new `key_of(name)`.
  - `_bound_s` reads through the new `_turns_setting(key, env=None)`, which
    `listed(env=None)` also uses for `start.order` (true where it can't be read).
  - Every name and parameter the tests replace (`_key`, `_skipped`, `_is_tender`,
    `_seat(key, cwd, tender)`, `_led(key, settings)`, `_load`, `_bound_s()`, `_short`,
    `_compose`, `_tender_lines`) is unchanged. Module text has a paragraph "The preview".
- `packages/rounds/pyproject.toml`: the entry `rounds = "moxi_rounds.start_preview:preview"`;
  a sentence on the turns extra's comment. No floor or extra changed.
- `packages/rounds/README.md`: the skill's line where the README names the skill; a
  paragraph after "The start lines" (what the count reads, that its round lines are the
  index's, that it counts from the last day, the skill's placement).
- `packages/rounds/CHANGELOG.md`: one entry under Unreleased.

Source files the text didn't foresee (both tests that pin a set this change adds to):

- `packages/rounds/tests/test_api.py`: the set of entry-point groups rounds registers
  gains `moxi.turns.start_previews`. Test whose claim changed:
  `test_the_package_registers_its_module_its_listener_its_refusal_and_no_git_hook`.
- `packages/rounds/tests/test_unfenced.py`: the choke-point allowlist: the two `_bound_s`
  entries (`moxi.config.load`, `moxi.config.schema_for`) now name `_turns_setting`, where
  the same read moved (its reason also names the start list), and one new entry,
  `start_preview.py` / `_placed` / `moxi.paths as a module` (the home folder for OpenCode's
  read). Test whose claim changed: `test_nothing_in_rounds_places_a_file_past_the_choke_points`
  (the list it holds; what it proves is the same).

`.refs-allow` was not needed (the refs check passed).

## Tests added or changed

Changed: `packages/fleet/tests/test_start.py` (cases added, none changed),
`packages/rounds/tests/test_api.py`, `packages/rounds/tests/test_unfenced.py` (above).
Added: `packages/rounds/tests/test_start_preview.py` (48 cases). `test_start_lines.py` is
unchanged: its tests pass as they are.

fleet (`tests/test_start.py`, new cases):
- `test_the_preview_is_registered_for_the_start_count`: the installed entry's target.
- `test_a_leads_preview_is_its_start_text_with_and_without_an_owner`: text equals
  `answer` for the same environment, before and after `launcher_owner` is set; the other
  fields at their defaults, note and `if_off` as asked.
- `test_the_launchs_setting_makes_a_lead_and_decides_over_env`: lead by the setting
  alone (equals `answer`), setting false with the variable set: None, a setting that is
  not `True`: None, neither: None. Lead by the environment alone is the case above.
- `test_an_empty_env_is_no_lead_and_the_text_reads_this_processs_env`.
- `test_with_no_turns_or_an_older_one_the_preview_gives_none` (absent, older).
- `test_turns_counts_the_leads_text`: through `start_parts`/`start_cost` with only
  fleet's preview and listener: the row's `chars` is the text's length, its note and
  `if_off`; with fleet in `off` it counts 0.
- `test_the_start_row_loads_no_more_than_the_api`: a fresh `-I` interpreter loads only
  `moxi_fleet.start` beyond `moxi_fleet.api`.

rounds (`tests/test_start_preview.py`):
- Equal to `listener.start` (no handoff, `next_line` held past the bound): two open
  rounds (and the part's fields); more rounds than shown; `start_lines.max` reached; a
  round whose log can't be read; a landing and a failed job in the last day; the tender
  with and without rounds (and the two notes). Plus: a handoff the start would read is
  not asked (`handoffs_asked == []`) and the lines count from the last day.
- No lines: no name, a name that leads nothing, a headless launch, rounds off the list
  (shipped default and a set list), where `_Reading`, `queue_read.read` and `index.glance`
  are never reached. A start list that can't be read is read as holding rounds; the start
  list is read from the request's environment, not this process's.
- The name: `request.name` before the environment's, `@scope` left off; with comms not
  installed, the environment's alone.
- `next_line`, `seat_handoff`, `start_skipped`, `ready` and `_spawn` never called, with
  `subprocess.Popen`, `os.posix_spawn`, `os.posix_spawnp`, `os.fork` and `os.system`
  made to raise.
- Nothing changes: every file name and byte under the test's tmp (home, projects, notes)
  and the fence's short folder (module homes) the same before and after, with an index
  and with none (it stays absent), and `caplog` at DEBUG holds no record.
- Unknown: a queue read held past a short bound raises `Late`; an index read that fails
  raises its `OSError`; in both `start_parts` gives rounds as unknown ("its preview raised
  Late" / "... OSError") while a stand-in package's row is right (10 chars). A start in
  the same two cases gives what it gives today (the late case: the short lines and `in
  the last day: not read in time`, no log record; the failed index: nothing, and one info
  record "the rounds could not be listed: the index is locked").
- The skill: placed for Claude Code and for Codex; not placed (and a tool with no
  folder); the placed file's own words count (a folded `>-` description); a folder from the
  person's own `harnesses` setting; OpenCode with no switch, each switch on, and a switch
  at `0`; `skills` unset, empty, keeping it, keeping others; a file with no front matter,
  no name, no description or an unclosed block raises `ValueError`; a non-UTF-8 file
  raises `UnicodeError` and a folder in the file's place raises `OSError`; an agent that
  leads nothing, and rounds off the list, still get the skill's part alone.
- Through turns: the installed entry is found; with rounds on the list the text row's
  `chars` is the text's length with its note and `if_off`, the skill row counts the line;
  with rounds in `off` the text row counts 0 and the skill row still counts. Off the list:
  no text row, `rounds` in `unlisted`, the skill row there. Other packages' previews and
  listeners are filtered out of `modules.extensions` for these.
- turns absent or older than 16: None. A fresh `-I` interpreter loads only stdlib,
  `moxi_rounds` and `moxi_rounds.start_preview` for `import moxi_rounds.start_preview`.

All of fleet's new preview cases and every case of `test_start_preview.py` are red at the
start commit (checked with the start commit's sources: 6 fleet cases fail, the rounds file
fails to import). The registration case is red with the start commit's `pyproject.toml`.

## Rows through turns, as `as_dict()` printed

A lead of two fresh open rounds of a test project, the skill placed for Claude Code, only
rounds' preview and listener installed, rounds on the start list:

```
{"name": "rounds", "kind": "text", "route": "start-list", "is_known": true, "reason": null,
 "is_off": false, "chars": 127, "tokens": 30, "uncut_chars": 127, "is_cut": false,
 "whole_by_off": false, "later_chars": 0, "later_tokens": 0, "most_chars": null,
 "most_tokens": null, "note": "the rounds it leads",
 "if_off": "it won't be told where its rounds stand", "sized_at": null,
 "sized_elsewhere": false}
{"name": "rounds", "kind": "skill", "route": "start-list", "is_known": true, "reason": null,
 "is_off": false, "chars": 464, "tokens": 120, "uncut_chars": 464, "is_cut": false,
 "whole_by_off": false, "later_chars": 0, "later_tokens": 0, "most_chars": null,
 "most_tokens": null, "note": "a skill's name and line", "if_off": "it won't get this text",
 "sized_at": null, "sized_elsewhere": false}
```

The same lead's real start (`listener.start`, real `next_line`, no handoff): 93 characters
(`rounds: you lead 2 open rounds.` and two `proj-a/<slug>: next: design ready` lines).
The preview's 127 are the same lines with the short form `next: design ready (from the
index)`, 17 characters more per round. The skill row's `route` reads `start-list` and its
`if_off` `it won't get this text` because turns fills its own defaults for a skill part
(the part's `if_off` is empty as asked).

## Suites run

All runs as an ordinary user, umask 022, `UV_PYTHON=3.12`, `-n 4`, from each package's
folder with `uv run --locked --all-packages pytest`.

- fleet, whole suite in 2 parts: 128 passed, 0 failed, 0 skipped (about 5 s).
- rounds, whole suite in 13 parts of 20 files: 11,967 passed, 68 failed, 5 skipped (about
  1,050 s). The 68 failures are all in `tests/test_rule.py` (`moxi rounds: error:
  unrecognized arguments: Q1` and similar from `moxi rounds rule`); the same file at the
  start commit, with this work stashed, gives the same 68 failed and 102 passed, so they
  are not this change's. Two parts first failed on `test_api.py` and `test_unfenced.py`
  (the pinned sets above); after the fix both parts were run again and pass (767 passed;
  862 passed, 1 skipped), and those counts are in the total. Browser, slow, build and live
  tiers are deselected by the packages' `addopts` and were not run.
- Touched files as I went: `test_start_lines.py`, `test_listener.py`, `test_start_kind.py`
  (124 passed), `test_start_preview.py` (48 passed), fleet `test_start.py` (19 passed).

Five runs under `-n 2` of `tests/test_start_preview.py` (its cases wait on a 1.0 s and a
0.3 s bound): 48 passed each time, 6.66 s, 6.60 s, 6.59 s, 6.61 s, 6.65 s.

## Checks

- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times, reads, starts all pass). A first run named five test names
  that said "environment" or "folder"; they were renamed.
- `uv run --locked moxi-dev check --only lint`: exit 1, from the one known finding
  (deptry `DEP001 '_wmi'` in `packages/moxi-dev/tests/test_kit.py`). fleet's and rounds'
  import contracts are kept and their deptry runs are clean.

## The scan

`moxi publishing scan --ci --rev HEAD --from 27a19ac9c8319b834662a35cd20faeccfe4affe7 .`
was run over the build commit and this report before the push: exit 0, no output (run
again after this line was written: the same). My own read of `git diff 27a19ac9c..HEAD` found
no home path, machine name, user name, token or key.

## Choices

- Whether comms is installed: `moxi.modules.available("comms")` (importable), as
  `start_lines._load` asks it. Minor.
- "The tender without rounds of its own": the tender's lines hold no line of a round of
  its own (no open round led, nothing of its rounds landed or failed in the last day);
  then the note is `what the queue needs from it`. Minor.
- A start list that can't be read, or isn't a list, or a turns with no settings: read as
  holding rounds ("go on"). Minor.
- The preview's bound is `_bound_s()` with the start's `ANSWER_MARGIN_S`, read from this
  process's turns config as at a start. Minor.
- A read that fails without a log line at a start (`_is_tender`, `_landed` of an
  unreadable log, `_load`) gives what it gives at a start; only the reads whose failure a
  start logs (`_guarded`, `_led`) raise in a preview. Minor.
- OpenCode: a skills folder the person's own setting gives it is read first, then
  `~/.claude/skills` under the request environment's home (`moxi.paths.home`), not
  `CLAUDE_CONFIG_DIR`. A switch is on at `1` or `true`, any case, spaces stripped. Minor.
- "Placed" is `Path.exists()`: a broken link is not placed; a folder in the file's place
  raises. A `skills` setting given as one string is one name. Minor.
- The front matter is read by a small reader in `start_preview` (plain, quoted, folded and
  literal values, continuation lines joined by spaces), not a YAML library, since the
  module loads only the standard library. An escape inside a double-quoted value is kept
  as written. Minor; forecloses nothing.
- New public names inside the packages (not interface changes): `moxi_fleet.start.preview`,
  `TURNS_INTERFACE`, `LEAD_SETTING`; `start_lines.preview`, `Late`, `key_of`, `listed`;
  `start_preview.preview`, `skill_line`, `SKILL`, `TURNS_INTERFACE`. Neither package's
  interface number changed.

## For the lead

- After the change of the two `pyproject.toml` files run `uv sync --locked
  --reinstall-package moxi-fleet --reinstall-package moxi-rounds`, or the new entries are
  not found (the registration tests and the through-turns tests then fail).
- No config, setting or store migration.
- `tests/test_rule.py` in rounds fails at the start commit here (68 cases), not from this
  work.
- Not done here, as the text says: the changed test files on Windows and macOS, and a
  count held against a real agent's start.
