effort: high

# moxi uninstall: every module it pulled in stays, and is named

Start commit: `1afbf46ad78a2779ab75ac8dcc86e404dcb077c9` (Merge branch 'memory-list').
Build commit: `42f7be1dc71b1b35f3d05de4d167b91bd074cfcf` on `claude/cloud-uninstall-keeps-modules`.

Where the code had a point already: nothing of this was built at the start commit.
`_pulled_in` used `cli.required_modules` and `cli.users_of` as described.

One point where the request and today's code differ: "A module that the target pulled in
and the receipt asks for by itself: no second entry and no line, as today." Today there
is no second entry, but there IS a line (the start commit prints "turns was installed
for comms ..." even when the receipt asks for turns itself). The rule in point 1 gives
such a module no line, so the build follows point 1: no entry and no line. The test
`test_a_pulled_in_module_the_receipt_asks_for_by_itself_has_no_entry_or_line` is red at
the start commit for that reason only.

## What was built, file by file

- `packages/moxi/src/moxi/uninstall.py`
  - `Uninstaller._pulled_in` works out, at step 1 (before the teardown and before
    anything is removed), the modules that need an entry and a line, in name order.
    - uv tool environment: reads the receipt's requirements (`_receipt_reqs`, an entry
      that can't be read is left out because step 6's `tool_command` refuses that
      receipt with nothing changed). What the target pulled in = the walk from the
      target's distribution with the extras the receipt asks of it. What uv keeps =
      the walk from `without(receipt, module)`, never through the target.
    - plain environment: the target is walked with no extra; the roots of what is kept
      are every other installed module that the target did not pull in, each with no
      extra.
    - Each pulled-in module the kept walk doesn't reach is "loose"; `_entry_holders`
      gives an entry and a line to each loose module that no other loose module holds.
      Of loose modules that reach each other with nothing else holding them, the first
      by name stands for them. Computed from reach sets, so the answer does not depend
      on read order.
    - A pulled-in module that an unreadable requirement names (a line that does not
      parse, or a marker that can't be evaluated) is always kept and named.
  - `_Graph` (cached reads) and `_Graph.walk`: follows every installed distribution's
    requirements (third parties included), each with the extras it is asked with, all
    the way down; ends at a (distribution, extra) pair already seen, so cycles end.
  - `_requires_of`: reads a distribution's requirements for one extra exactly as
    `cli.requirements` does (same markers, same "extra adds" rule), but reports the
    names of lines it can't read instead of skipping them silently.
  - Module text, step 6, says the rule.
  - The report's sentence is unchanged. `_package_plan` is unchanged: it writes each
    named module as today's `keep` (its direct-URL source, or its bare name, no extra).
- `packages/moxi/src/moxi/cli.py`: `_marker_says(req, extra)` (new, private) returns
  True, False or None (marker can't be evaluated); `_applies` now returns
  `_marker_says(...) is True`, which is the same answer as before. `requirements`,
  `users_of`, `extra_installed` and `required_modules` are unchanged.
- `packages/moxi/tests/test_uninstall.py`: new tests (below) and the `kin` fixture,
  which extends the shared `CATALOG` with `monkeypatch.setitem` as the file does.
- `packages/moxi/tests/test_install.py` (not foreseen as a source of change): the fake
  uv's `Fake._install` now ends at a requirement it already followed, so a catalogue
  with two modules that require each other can be installed. Acyclic catalogues install
  exactly as before; no test's claim changed.
- `packages/moxi/CHANGELOG.md`: one bullet under Unreleased.
- `packages/moxi/README.md`: the `moxi uninstall` paragraph says what an uninstall
  leaves and names.

## Tests added (packages/moxi/tests/test_uninstall.py)

Red at the start commit is marked (red).

- `test_uninstall_keeps_and_names_a_module_an_unasked_extra_would_reach[plain|purge]`
  (red): memory requires turns, sessions, secrets; sessions offers extra turns; the
  receipt asks for memory alone. After the uninstall (with and without `--purge`) all
  three are installed, in the receipt, and named.
- `test_each_kept_module_goes_later_with_its_own_teardown` (red, because at the start
  turns is already gone): then sessions, turns and secrets one after another; each runs
  its own teardown, none takes another out, none names another.
- `test_a_plain_env_names_a_module_an_unasked_extra_would_reach` (red): the same in a
  plain environment; only moxi-memory is removed and all three are named.
- `test_a_plain_env_names_only_what_nothing_else_installed_requires` (red only by the
  order of the lines: the start prints them in metadata order): in a plain environment
  hub requires comms, comms requires turns: comms is named, turns is not; then memory
  names secrets and sessions (comms requires turns), and memory's own extra notes,
  installed beside it, is not followed.
- `test_a_receipt_that_asks_for_the_extra_holds_what_it_brings` (red): receipt asks for
  `moxi-sessions[turns]` beside memory: turns has no entry and no line, sessions has no
  line, secrets is kept and named.
- `test_a_module_a_pulled_in_one_requires_is_named_when_that_one_goes`: hub requires
  comms, comms requires turns: turns stays, comms is named and turns is not; after
  `moxi uninstall comms`, turns is kept and named. This one is GREEN at the start commit
  (there `users_of(turns)` finds comms, and the closure from comms keeps turns); it is
  kept as the case's proof.
- `test_a_module_the_receipt_s_extra_of_the_target_brings_is_kept_and_named` (red):
  `moxi-memory[notes]`: notes is kept and named.
- `test_a_module_the_target_s_extra_of_a_kept_one_brings_is_kept_and_named` (red): desk
  requires `moxi-sessions[turns]`, the receipt asks for sessions alone: sessions is
  written as it is with no line; turns is kept and named.
- `test_two_modules_that_require_each_other_end_the_walk` (red: at the start both go
  silently): ying and yang require each other; yang (first by name) gets the entry and
  the line, ying is held by it, both stay installed.
- `test_the_modules_named_are_the_same_whatever_order_they_are_read_in[forwards|backwards]`
  (red): the module map read in either order gives the same answer.
- `test_a_requirement_that_cannot_be_read_keeps_and_names_its_module` (red): hub's line
  for comms does not parse: comms is still kept and named, and holds turns.
- `test_a_pulled_in_module_the_receipt_asks_for_by_itself_has_no_entry_or_line` (red,
  see above): turns in the receipt by itself: one `--with moxi-turns`, no line.

No existing test was changed, loosened, skipped or removed; no test's claim changed.
`test_uninstalling_a_module_taken_through_an_extra_drops_the_extra` (cache through
`moxi-comms[cache]`) passes unchanged. No added test waits on time, a process or a
socket, so no five-times run was needed.

## Suites run

All as an ordinary user, `UV_PYTHON=3.12`, umask 022.

- `tests/test_uninstall.py` + `tests/test_install.py` during the work: 164 passed,
  4 skipped (`-n 4`).
- The 13 new red items checked against the start commit's `uninstall.py` and `cli.py`:
  13 failed there, 46 passed, 2 skipped; with the build the whole file: 59 passed,
  2 skipped (Windows-only tests).
- Whole suite of packages/moxi, 103 files in 18 parts of up to 6 files, `-n 4`:
  **7204 passed, 198 skipped, 0 failed**, 198 s wall. Every part exited 0.
- `uv run --locked moxi-dev check --static` from the repo root: exit 0 (tags, refs,
  names, ruff, release, pronouns, machine, times, reads, starts all pass).
- `uv run --locked moxi-dev check --only lint`: exit 1, only from the known deptry
  finding `packages/moxi-dev/tests/test_kit.py:960:12: DEP001 '_wmi'` (red at the
  start commit, not in a touched file). Every other package's lint passes, moxi's too.

## One try with the real uv

Done here, in a temporary home with `UV_TOOL_DIR` and `UV_TOOL_BIN_DIR` inside it,
wheels of moxi, turns, sessions, secrets and memory built from this checkout,
`uv tool install moxi --with moxi-memory --find-links <wheels>`, then
`moxi uninstall memory` (the temporary home's path is shown as `<tmp>`):

Before:

```
[tool]
requirements = [
    { name = "moxi" },
    { name = "moxi-memory" },
]
python = "3.12"
...
$ uv tool list --show-with
moxi v0.1.16 [with: moxi-memory]
```

The uninstall:

```
memory: Claude Code's settings (<tmp>/home/.claude/settings.json) are left as they are. ...
$ uv tool install moxi --with moxi-secrets --with moxi-sessions --with moxi-turns --python 3.12 --find-links file://<tmp>/wheels
Uninstalled 1 package in 1ms
 - moxi-memory==0.1.2
uninstalled memory (moxi-memory 0.1.2)
secrets was installed for memory, and nothing else requires it now; uninstall it with: moxi uninstall secrets
sessions was installed for memory, and nothing else requires it now; uninstall it with: moxi uninstall sessions
turns was installed for memory, and nothing else requires it now; uninstall it with: moxi uninstall turns
exit 0
```

After:

```
[tool]
requirements = [
    { name = "moxi" },
    { name = "moxi-secrets" },
    { name = "moxi-sessions" },
    { name = "moxi-turns" },
]
$ uv tool list --show-with
moxi v0.1.16 [with: moxi-secrets, moxi-sessions, moxi-turns]
installed: moxi, moxi-secrets, moxi-sessions, moxi-turns
```

The temporary home was removed afterwards.

## Failures and their causes

None of mine. The lint step's `_wmi` finding is the known one in moxi-dev's tests.
Not run here: the tests on Windows and macOS.

## Choices

- Receipt-held module's line (see the top): no line, per point 1; today's code prints
  one. Minor; forecloses nothing.
- Modules that require each other with nothing else holding them: point 3 can't hold
  for both, so the first by name gets the entry and line, the others are held by it.
  Order-independent. Minor; uninstalling either later is refused while the other
  requires it, as before.
- Plain environment: "asked for" = every other installed module that the target did not
  pull in, each with no extra; the walk below them follows the extras each requirement
  names (a module required outright as `moxi-x[y]` holds what `y` brings). Minor.
- The kept walk never goes through the target's own distribution, even if something
  kept would ask for it through an extra not named for it: that errs toward keeping
  and naming. Minor.
- An unreadable requirement: in the target's walk its name is followed (counted as
  pulled in); in the kept walk it is not followed (not counted as holding). A pulled-in
  module so named always gets an entry and a line. Minor.
- Names in the report come in name order (today's came in metadata order). Minor.
- Third-party modules in tests (hub, desk, pair, ying, yang) are installed with
  `--third-party`, since the install gate takes only listed first-party names.

## Deploy steps

None: no config key, setting or store changes.

## For the lead

- The test for "target requires B, B requires C" is green at the start commit too.
- `moxi publishing scan --ci --rev HEAD --from 1afbf46ad78a2779ab75ac8dcc86e404dcb077c9 .`
  over both commits and the tree: exit 0, no output (only uv's build lines). Run again
  after this paragraph was added: exit 0. My own read of the diff found no home path,
  machine name, user name, token or key.
