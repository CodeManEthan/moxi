effort: high

# A unit's words for a person: title, purpose, needed_by

Start commit: `decb3eec46c4963daf6fee25a47012092734d5fa` (on `origin/ci/queue-decb3eec46c4-957`,
"Merge branch 'own-sessions-start'"). Branch: `claude/cloud-usf-b4-unit-words`.

Every point was built. The start commit had none of this work. No point contradicted the
code, and no point was left out.

## What was built, file by file

- `packages/moxi/src/moxi/modules.py`
  - `ANNOUNCES` is 6. Its comment names what schema 6 adds.
  - `_DAEMON_KEYS` gains `needed_by`, `purpose` and `title`. `_TIMER_KEYS` gains `purpose`
    and `title`, and is now written one entry per line in sorted order, as
    `_DAEMON_KEYS` is.
  - `_WORDS_SCHEMA = 6`, and `_WORDS_CHARS`: each key with its limit (40, 160, 160).
  - `_unit` checks each key that is present with `_words_problem`, and refuses with
    `has <entry> <key> = <value>; <why>`. The reasons are:
    - not text: `it must be text, one line of at most N characters`
    - blank: `it must not be empty`
    - more than one line: `it must be one line`
    - too long: `it has N characters; it must have at most M`
  - `needed_by` on a timer is refused with `has TIMERS['x'] key 'needed_by', a daemon's
    key; a timer has none`.
  - `words_schema_problem(where, kind, entry, announces)` is new. It has the same form as
    the other schema checks: `has <entry> <key> = <value>, a <daemon|timer> key that comes
    with ANNOUNCES = 6; the module announces N`. `_across` calls it for both `DAEMONS` and
    `TIMERS`.
  - The module docstring explains the three keys. It says they are written into no unit
    file and covered by no digest, and that `doc` is the line the unit file carries.
- `packages/moxi/src/moxi/units/_declare.py`: a run-time declaration is held to
  `words_schema_problem` too. The docstring lists every key that needs a raised schema.
- `packages/moxi/src/moxi/units/_backend.py`: `Spec` (documented as "One declared unit,
  resolved for writing") gains `title`, `purpose` and `needed_by`. Each is `str | None`,
  defaults to None and has `compare=False`. The docstring says no backend writes them.
- `packages/moxi/src/moxi/units/_plan.py`: the planner fills those three `Spec` fields
  from the entry.
- `packages/moxi/README.md`: a new section, "A module's announcement", under Modules. It
  covers what `ANNOUNCES` is, and that a raised key is refused under a lower schema. It
  says an older core refuses a module announcing a newer schema as a whole, and that a
  release raises the module's floor on the core. It lists a declaration's keys, with the
  three new ones and their limits.
- `packages/moxi/CHANGELOG.md`: one bullet at the top of Unreleased.

No version number or floor was changed. No other package, page, command output or
module declaration was touched. No package's own `ANNOUNCES` was raised.

The brief estimated about 9 files; the build touched 11. The source file it didn't name
is `units/_plan.py`, which is where `Spec` is built from the entry, so the three fields
are filled there. The rest are the README, the CHANGELOG and 5 test files.

## Tests added (all in packages/moxi/tests)

- `test_announcement.py`
  - `test_a_units_words_are_refused_under_schema_five_and_read_under_six`, 5 cases:
    `title`, `purpose` and `needed_by` on a daemon, and `title` and `purpose` on a timer.
    It proves each is refused at 5 with the exact message, and read at 6.
  - `test_a_units_words_of_the_most_characters_each_key_takes_are_read`: 40, 160 and 160
    characters are accepted.
  - `test_a_units_words_are_one_line_of_text_within_their_length`, 9 cases: empty, blank,
    `\n`, `\r`, 41, 161 and 161 characters, an int and None. It proves the exact message
    of each, naming the entry and the key.
  - `test_needed_by_is_a_daemons_key_a_timer_is_refused`: the exact message.
- `test_units.py`
  - `test_a_run_time_units_words_need_the_schema_that_reads_them`, 10 cases: each key and
    kind under 5 and 6. It proves the exact rejection at 5 and that the entry is read at 6.
  - `test_a_run_time_units_words_are_held_to_the_announcements_rules`: a run-time title
    that is too long, and `needed_by` on a run-time timer, are rejected with their
    messages.
  - `test_a_units_spec_carries_its_words_and_none_without_them`: the `Spec` that plan
    hands the backend carries the words. This holds for an announced daemon, an announced
    timer and a run-time daemon. A unit with none has None in each, and `doc` stays as it
    was.
  - `test_a_units_words_change_no_text_no_digest_and_no_written_unit`, on the fake
    backend. Adding the words, and then changing one, leaves every unit's action, paths,
    texts and digest the same. It also leaves the bytes of the applied files, the
    unit-writes record and `_declare.digest` unchanged.
- `test_units_systemd.py`, `test_units_launchd.py` and `test_units_schtasks.py`, one test
  each, through the real writer: `test_a_units_words_for_a_person_change_no_unit_file_and_no_digest`
  (`..._no_task_and_no_digest` on Task Scheduler). Plan and apply a daemon and a
  switched timer without the words, then with all three, then with `purpose` changed.
  The planned action, paths, texts and digest stay the same each time. So do the bytes
  of the written files (systemd units, launchd plists) and the registered task XML (Task
  Scheduler).
- Each is red without its rule: the schema tests fail without the schema check, and the
  value tests fail without `_words_problem`. I also ran a mutation check: I made the
  systemd and Task Scheduler writers use `purpose` in the description, and added
  `purpose` to `DIGEST_KEYS`. All four "no change" tests went red, and the source was
  restored.

**Tests whose claim changed:** `test_announcement.py::test_a_newer_schema_is_broken_and_says_to_upgrade`
now announces 7 (key `a_key_from_schema_seven`) and pins `ANNOUNCES == 6` and "knows up to
6". It still proves that a newer schema is refused as a whole. No test was removed,
loosened or skipped.

Pinned sets: I searched packages/moxi and packages/moxi-dev for `stop_command`,
`memory_swap_max`, `ANNOUNCES` and the number 5. Nothing else pins the newest schema or
the declared-key sets: moxi-dev's contract test reads `modules.ANNOUNCES` relatively.

None of the new tests waits on time, a process or a socket, so no five-times run was
needed.

## Suites run (packages/moxi, as an ordinary user, umask 022, UV_PYTHON=3.12, -n 4)

- Before the change (start commit), modules, announcement, units, the systemd, launchd
  and schtasks writers, install and contract: 834 passed, 15 skipped, 9.2 s.
- After the change, the same files: 866 passed, 15 skipped, 0 failed, 9.0 s.
- The whole suite, meant to run in four parts:
  - Part 0 (27 files): 1687 passed, 15 skipped, 18 s.
  - Parts 1 to 3 couldn't read their file lists as the test user, so each ran the whole
    suite instead: 7224 passed, 198 skipped, 0 failed, about 88 s, three times.
  - So the whole suite ran clean three times.
- `uv run --locked moxi-dev check --static`: exit 0, 155 s. Every step that ran passed
  (tags, refs, names, ruff, release, pronouns, machine, times, reads, starts).
- `uv run --locked moxi-dev check --only lint`: exit 1, from one finding: deptry's
  `DEP001 '_wmi'` in `packages/moxi-dev/tests/test_kit.py:960`. That is the known
  sandbox finding and not in a file this work touched. Nothing else was found.

Failures: none of mine. The skips are the suite's own platform and live-system skips.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from decb3eec46c4963daf6fee25a47012092734d5fa .`

It ran once over the build commit and again after the report commit. Both exits were 0
and the output was empty, apart from uv's own deprecation warnings about the
native-tls setting. My own read of `git diff decb3eec4..HEAD` found no home path,
machine name, user name, token or key.

## Choices

1. **"The core's own type for a declared unit" means `moxi.units._backend.Spec`** (minor).
   Its docstring calls it "One declared unit", and plan hands it to every backend. It is
   not in `moxi.units.__all__`. A page today reads `moxi.units.declarations(module)`,
   whose entries already hold the raw keys. Exporting `Spec`, or adding the words to
   `UnitChange`, was not asked for and was left out. That forecloses nothing: either can
   be added later.
2. **The README had no list of a declaration's keys and no explanation of the
   announcement** (minor). I added a short section, "A module's announcement", under
   "Modules", as the place the brief asked the words to go.
3. **`needed_by` on a timer gets its own message** (minor). Without one, the general
   message would have said "which this moxi does not know".
4. **What counts as one line, empty and a character** (minor). "One line" means
   `str.splitlines()` gives one line, so `\r`, `\v` and `\u2028` are refused as well as
   `\n`. A trailing newline is refused too. That is stricter than `doc`'s `\n` check;
   the reading that changes least wasn't clear, and a page needs a single line. "Empty"
   includes whitespace only. Characters are code points (`len`).
5. **When several of the words fail the schema check, the message names the first, in
   the order `title`, `purpose`, `needed_by`** (minor). This matches how each existing
   check names one problem.
6. **The three `Spec` fields have `compare=False`** (minor). This keeps a change to them
   out of `Spec`'s equality, as `entry` is, though nothing compares `Spec` values today.
7. **`_TIMER_KEYS` is written one entry per line in sorted order** (minor). It was one
   inline set, and the rules ask for an added entry on its own line in sorted order.

## For the lead

- No deploy step, no settings change and no store migration.
- An older core refuses any module that announces 6, as a whole. So the first module
  release that uses these keys has to raise its floor on the core to a release that
  includes this change. `moxi publishing bump` sets that floor; this build changes no
  floor.
- The commit messages end in `[skip ci]` and carry no session line.
