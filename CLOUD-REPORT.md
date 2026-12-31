# Cloud build: launch-helper B4 (launcher-catalog-print)

Stage B4 of the launch-helper design, built in a cloud session on branch
`claude/cloud-build-lnh-b4` from `f621d796121235551e8f5f9aa79fc283b11cc64b`. This file
stands for the round folder's `b4-build.md`. Every run below was on this cloud machine
(Linux, 4 cores), as a non-root user `checker`.

## S1: the child's and the queue entry's keys in one definition

Commit `0853af839` ("launcher: a child's status keys, tables and slot list in one
definition"; its message was pushed without a blank line after the subject, so the whole
paragraph reads as the subject in a one-line log; it was pushed, so it was not amended).

What it built:

- `children.KeySpec` gains `check` (the function that says why a value is refused, where
  type, values and bounds don't say it all), `keys` (a table's own keys), `examples`
  (values given only as suggestions) and `look_up` (the command that lists the values
  this computer has).
- `status`, `status_label` and `status_tags` are in `children.KEYS`, each with its own
  check (`_status_problem`, `_status_label_problem`, `_status_tags_problem`); the branch
  in `_check_keys_all` that checked them apart is gone. The refusals keep their words
  and hints, byte for byte (`status must be 'parent-tools'`, `fix status in child.NAME`,
  and so on); `test_the_status_keys_and_a_slot_list_are_refused_with_their_own_words`
  pins them. The keys' defaults are `""`, `""` and `[]`, which `listen_status` reads as
  unset as before (`child.get(STATUS) == STATUS_PARENT_TOOLS`, `status_label or name`,
  `status_tags or []`).
- `children.TABLES` defines the tables a child holds (`report`, whose keys are
  `REPORT_KEYS`; `child`, its own children, each a child preset of `KEYS`), and
  `children.ROW_FORMS` defines `slot` as a list (check `_slot_list_problem`). The slot
  list branch now reads `ROW_FORMS`; its refusal keeps its words and hint.
- `rotation.KEYS`, `rotation.FORK_BASE_KEYS` and `rotation.LIMIT_KEYS` are mappings of
  `KeySpec` instead of tuples of names: type, default, values or examples, bounds and a
  doc line each, built from the constants the check reads (`MAX_RUNNING`,
  `WALL_CLOCK_S`, `BUILDS_PER_DAY`, `TARGETS`, `WORKS`). `limit` and `fork_base` are
  `table` specs whose `keys` are the inner tables' specs. The check's code is unchanged:
  `key not in KEYS` and `", ".join(KEYS)` read a mapping as they read the tuple.
- Home's child form (`pagehandlers.child_keys`, `child_fields`) gets the three status
  fields from `KEYS` with no list typed anywhere, and two new lists, `table_fields`
  (`children.TABLES`) and `list_forms` (`children.ROW_FORMS`).
- **A file beyond the 12:** `src/moxi_launcher/page.py`. `/api/catalog` has a declared
  answer shape, and the server refused the new `table_fields` and `list_forms` keys as
  undeclared (a 500 in `test_the_catalog_marks_the_keys_a_fork_leaves_unused_on_the_fork_form_only`).
  Two `Out("list", items=FIELD)` lines in `CHILD_FIELDS` and two in `CATALOG`'s
  `child_keys`, and its comment. `page.py`'s `CHILD_VALUES` reads `KEYS`, so the status
  keys now pass Home's save as typed child keys too; before, they fell to the catalog
  row parser, which has no such row.

The test that asks the check itself, `tests/test_page_child_preset.py`:
`test_every_key_the_child_check_takes_is_a_field_of_homes_child_form[START-HARNESS]`,
14 cases (fork and fresh, on each harness that runs children). It holds a whole child
preset per start, reads every name `children`'s source compares a key with, subscripts,
`.get`s or keys a dict with (constants and module-level names resolved, a tuple or
frozenset of names included), adds every catalog row's name, and tries each one at a
time with several values on the whole preset through `check_child_problems`. A key is
taken when one value passes, or, for a name that is no catalog row, when no value is
refused with the words that it is no key or not on this start. Rows the launcher sets
itself (`owned`) are left out (see the decisions). Every key taken must be a field of
Home's form for that start (`definition_fields`, the start's `rows_by_start`, without
the descriptors marked `unused for a fork`, and `table_fields`); every report key in
`report_fields`; every non-list row taken as a list in `list_forms`.

**Red first, on the untouched code** (the test as first written, before any source
change; `fresh-claude` shown, all 14 cases failed the same way):

```text
E       AssertionError: child status status_label status_tags
E       assert ['child', 'st...'status_tags'] == []
E         Left contains 4 more items, first extra item: 'child'
FAILED packages/launcher/tests/test_page_child_preset.py::test_every_key_the_child_check_takes_is_a_field_of_homes_child_form[fresh-claude]
1 failed, 41 deselected in 0.42s
```

After S1 the 14 pass. While writing S2 a hole showed: once the branch went, the status
names stood in the source only as `KEYS`' dict keys, so the first candidate reader no
longer found them. S2 widens the reader to dict keys and to names holding tuples; a
mutation (the `status` spec's value removed) then fails the value test with
`['status=parent-tools']`.

Also in `tests/test_children.py`:
`test_the_status_keys_and_a_slot_list_are_refused_with_their_own_words` (8 cases) and
`test_the_status_keys_are_child_keys_each_with_a_check_of_its_own`.

Runs for S1, before its commit:

- `test_page_child_preset.py` + `test_children.py` + `test_page.py` +
  `test_rotation.py` + `test_listen_status.py`: 393 passed.
- the child, page, rotation, presets, forkbase, room-floor, caller and parent-refuse
  test files (31 files): 2708 passed, 3 skipped, 195 s, -n 2.
- ruff on the touched files: clean. `moxi-dev check --only names` and `--only refs` on
  `packages/launcher`: no findings.

What S2 must know: the definitions to print are `children.KEYS`, `REPORT_KEYS`,
`TABLES`, `ROW_FORMS`, `rotation.KEYS` and its tables' `keys`; `KeySpec.examples` and
`look_up` exist for it.

## S2: the printed text and --json

Commit `a1e756959` ("launcher: the catalog prints every key a preset takes").

What it built:

- `catalog.Row.look_up`, a row field the loader reads and checks (one line of a
  command), documented in `catalog`'s field list; added to `OWN_FIELDS`, not to
  `PANEL_FIELDS`, which `test_catalog_panel.py` pins. `catalog/launcher.toml`:
  `project` → `moxi projects list`, `account` → `moxi config moxi`, `slot` →
  `moxi slots list`.
- `catalog.describe` (the `--json` row) gains `label`, `group`, `danger`, `items`,
  `since` and `look_up`; every field it gave before stays, with the same values.
- `moxi launcher catalog [HARNESS]` prints, under each row line that was there before, a
  line of facts: `values: ...` where the check refuses anything else (enum rows, bools,
  a key spec's values), `for example: ...` where the values are only suggestions (a
  string or path row's catalog values, as a model's; a key spec's `examples`), bounds
  (`from 1 to 20`), `default: ...` (the shipped one, when set), `yours: ...` (your
  `[defaults]` value, when there is one; `presets.read()`, nothing written, nothing when
  the file can't be read), `values here: COMMAND` (with `(needs MODULE, which is not
  installed)` when the command's module is not here) and `can do harm: ...` (`danger`).
  Each group ends with `N of these rows a preset can set here; each other row says why
  not`, counting the rows with an option that are offered here; an owned, retired or
  unoffered row keeps its line and its reason and is not counted.
- `moxi launcher catalog presets [--json]`: for `seat` (`home`, `child.NAME`),
  `project` (`child.NAME`), `defaults` (`child.NAME`, and the two rows `PER_SEAT`
  refuses there, with why), `child` (every `KEYS` key, `FORK_UNUSED` ones marked
  `not on a fork`; every `report.KEY`; the `child` table; `slot` as a list; and the line
  for the rows a child takes, naming `FORK_ROWS` and `NO_CHILDREN`) and `rotation`
  (every entry key, every `limit.KEY` and `fork_base.KEY`, and `max_age_s` and
  `min_jobs` marked `ignored`, accepted and ignored with a warning). All of it is read
  from those definitions; the only words typed in `cli.py` are the doc lines for
  `home`, `child.NAME` and the row line, which have no spec of their own (see the
  decisions). `--json` with no harness holds the same under `presets`; `--json` for one
  harness gets no new top-level key.
- `catalog`'s help and description, the module docstring's usage line, README (the
  catalog paragraph and the command table) and CHANGELOG (two entries under
  Unreleased).

Readers of `--json` today: no shipped code reads `moxi launcher catalog --json`
(searched every package's `src`, the web sources, the docs and the skills; Home reads
`/api/catalog`, not this command). The readers are the launcher's own tests:
`test_cli.py`'s `test_catalog_json_for_one_harness`,
`test_catalog_for_a_plain_harness_offers_no_launcher_row_its_launch_refuses` and
`test_catalog_for_claude_or_codex_lists_the_launcher_rows_as_before`, all passing
unchanged.

Sizes on this install, with every module present: `moxi launcher catalog claude` 13,432
characters, `catalog presets` 12,008, `catalog` 28,570; `catalog claude --json` 49,704.

Tests, all in `tests/test_cli.py`:

- `test_every_key_the_child_check_takes_is_printed[START-HARNESS]` (14): the S1 probe,
  each key found in `catalog HARNESS` or `catalog presets`' child section, each report
  key as `report.KEY`, each list form.
- `test_every_value_the_child_check_takes_is_printed_with_its_key`: every word of
  `children`' source tried as each child key's and each report key's value on Claude
  Code; one the check takes, for a key that refuses some other word, must be on that
  key's lines.
- `test_every_key_a_seat_a_project_and_defaults_take_is_printed[HARNESS]` (8): every
  name `presets`' source compares with and every row of every harness, written as one
  `[defaults]`, one seat and one project preset into the fenced config, checked by
  `presets.check`; each not refused `unknown-key` must be printed for that kind.
- `test_every_key_a_rotation_entry_and_its_tables_take_is_printed`: the same through
  `rotation.check_entry` for an entry, its `limit` and its `fork_base` table; a key
  warned `fork-base-ignored` must be printed as ignored.
- `test_every_danger_mark_and_shipped_default_is_printed`,
  `test_a_row_a_preset_cannot_set_is_printed_with_why_and_not_counted`,
  `test_yours_shows_the_value_your_defaults_set_and_writes_nothing`,
  `test_every_look_up_that_starts_with_moxi_answers_help` (each `moxi` command run
  in process with `--help`, exit 0, skipped where its module is not installed),
  `test_a_look_up_whose_module_is_not_here_is_printed_and_says_so`,
  `test_catalog_json_for_one_harness_only_gains_fields`.

Mutations tried by hand and put back: the `status` spec's value removed (the value test
fails), `home` left out of the seat list (the seat test fails, 8 cases), the ignored
fork-base keys left out (the rotation test fails on `max_age_s`).

Older assertions changed: none. One was kept by changing the build instead: a closing
line under the last group ("moxi launcher catalog presets lists ...") broke
`test_catalog_lists_every_group_with_its_rows`, which reads every unindented line as a
group, so the pointer went into the verb's help and description instead.

Runs for S2: `test_cli.py` + `test_page_child_preset.py` 265 passed; ruff clean;
`--only names` and `--only refs` no findings. The whole-suite runs are in the Hand-in
section.

## Decisions the design left open

1. **Owned rows the child check takes.** The child check refuses only unknown and retired
   rows, so it takes a row the launcher sets itself (`append_system_prompt_file`,
   `plugin_dir`, `resume`, `session_id` on Claude Code). The design says such a row is
   not one a preset can set; the brief says a preset accepted today stays accepted. I
   kept the check as it is, left those rows out of the S1 test's expected set, and the
   text prints them as `set by the launcher`, uncounted. Weight: minor. Forecloses
   nothing; whether the child check should refuse them is the lead's.
2. **`skills` has no `values here:`.** No `moxi` command lists the skills this computer
   has, and a shell listing is not one command on every system. Adding such a command is
   beyond the stage's files. Weight: minor; B2's skill can look the folders up itself.
3. **`account`'s look-up is `moxi config moxi`**, which shows every core setting, the
   `accounts` rows among them; there is no command that lists accounts alone.
4. **Three doc lines are typed in `cli.py`**: the seat's `home` (presets.py, which
   holds `HOME`, is not among the stage's files), the `child.NAME` table of a seat,
   project or `[defaults]`, and the line for the rows a child takes. The keys and every
   value, bound and default are read from the definitions. Weight: minor; moving `home`
   into a `KeySpec` in `presets.py` would close it.
5. **The child section's cases** are only those a definition gives (`FORK_UNUSED`,
   `NO_CHILDREN`, `FORK_ROWS`, the report table, nested children); other between-key
   rules (`parent_replies` on a harness whose turns can't read the turn's text, and so
   on) are not printed as cases. Weight: minor.
6. **`yours:` is printed for catalog rows only**, from `[defaults]`; a
   `[defaults.child.NAME]` value is not shown beside the child keys.
7. **Text layout:** the facts go on one indented line under each row, so every older
   reader of the row lines (`line.split()[0]`) keeps working.
8. No switch is added; nothing needs a deploy step.

## Whole-suite runs before hand-in (this cloud machine, -n 2)

- Baseline, started at the base before any edit: 15127 passed, 14 skipped, 1048.9 s.
  It ran on while S1 was being written (and the tree was stashed for about a second by
  a slip of mine, then restored whole), so its later subprocess tests ran part-S1 code;
  it was green either way. Nothing was red at the base that I saw.
- Launcher, whole, at the S2 tip before its commit: **15180 passed, 14 skipped**,
  965.2 s, no failure.
- Launcher browser tests (`-m browser`, Chromium 1243 linked as the revision 1248 the
  workspace's Playwright asks for), in three parts: the first 19 `test_browser_*` files
  356 passed (1433.8 s); the next 10, 141 passed (671.9 s); the last 9, 110 passed
  (415.2 s). **607 passed.** The 14 skips of the plain suite are tests that need a
  harness or a system this machine lacks; none is new.
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns,
  machine, times, reads, starts pass). `moxi-dev check --only lint packages/launcher`:
  sync pass, lint pass (import contracts 2 kept, deptry clean), exit 0.
- No test added or changed waits on time, a process or a socket, so no five repeats are
  owed.
- I broke "one pytest run at a time" early on: while the baseline ran in the
  background I ran three short runs of the new test beside it (under 2 s each). Every
  run after that was alone.

## The cloud session

- **The notes copy** was at `/home/user/moxi-notes`, beside the checkout: 838M, 39,827
  files (all tracked). Its clone time can't be told from here. Read: the round folder's
  `cloud-prompt-b4.md`, `brief-b4-build-2.md`, `base-b4-2.md`, `note-b4.md`,
  `lead-notes.md`, `fold-v3.md`, `slices-b4.txt`, `recheck-v2.md` (its "B4 and B5" and
  the findings around it) and `design.md` sections 3, 12 and 13. Not read: the
  `versions/` copies and the other briefs, records and drafts, which the brief does not
  send a builder to. Missing: none of the files I was sent to; no `b4-build.md` existed
  (none was expected; this file stands for it).
- **Not done here that a builder on the lead's computer does:**
  - the rounds commands (`claim`, `next`, `check`, `merge-target`, `finish`, `switch`):
    no round store here; no switch was added, so none is owed;
  - Windows (mini-2) and macOS (mac-1) runs; owed below;
  - Firefox and WebKit browser runs, a render set and a look at the pictures the render
    tests write; owed below;
  - the commit skill's step (`moxi repo rules`, its Commit-Check trailer): commits were
    made by hand under this place's identity with `[skip ci]` as their last line;
  - the module-shaping skill: none here. I read CONTRIBUTING.md instead and kept to its
    naming (`_s` units, `look_up` as a `--json` field, keyword-only bools, sorted
    `__all__` entries) and its comment rules; the new public surface is
    `children.TABLES`, `children.ROW_FORMS`, `KeySpec`'s four fields, `Row.look_up` and
    the `catalog presets` word, each documented where it is defined.
- **Installed or worked around**, each a minute or less unless said: uv set to the
  system certificates; the user `checker` and its copies of uv and the CA bundle; tini
  from apt; the checkout handed to `checker` before each run; Chromium 1243 linked under
  the name of revision 1248; a wrapper that points HOME, MOXI_HOME, the XDG folders and
  MOXI_ANCHOR_HOME into `/home/checker/scratch` for the by-hand `moxi launcher catalog`
  runs. The 10-minute limit on a foreground command meant every long run went to the
  background with a log, and the browser suite had to be split into three to stay under
  25 minutes a part (the first part took 24).
- **Times (UTC):** first command 17:24:18; last push: the commit of this report, just
  after 19:02. Of the wall time about 85 minutes were test and check runs (baseline 17.5,
  S1's targeted run 3.3, whole suite 16.1, browser 42, static and lint about 6, short
  runs the rest).
- **Tokens**, from this session's transcript
  (`/root/.claude/projects/-home-user/<session>.jsonl`), summed once per message id at
  19:02:29: input 310; cache read 30,327,000; cache creation 227,408; output 87,855;
  165 requests.

## Hand-in

state: done
left: none
owed: a Windows run of the launcher suite on mini-2: `uv run --locked python -m pytest packages/launcher/tests -n 2 -q`
owed: a macOS run of the launcher suite on mac-1: `uv run --locked python -m pytest packages/launcher/tests -n 2 -q`
owed: the launcher browser tests in Firefox and WebKit: `uv run --locked python -m pytest packages/launcher/tests -m browser -n 2 -q --browser firefox --browser webkit`
owed: the render step at the tip and a look at its pictures: `moxi rounds render moxi/launch-helper B4`
owed: the scoped check in the cloud: `moxi rounds check moxi/launch-helper B4 --wait`

Both slices are built and pushed: S1 in `0853af839`, S2 in `a1e756959`, on
`claude/cloud-build-lnh-b4`. Nothing of either is left uncommitted. A file beyond the 12
changed: `src/moxi_launcher/page.py`, for the catalog answer's declared shape (S1). No
deploy step, no switch. `asks_less` is not printed or sent (B5's); `danger` is as it was.
The builder does not finish: the lead queues the check and the finish.
