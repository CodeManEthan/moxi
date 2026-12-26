effort: high

# Report: module facts in the core (packages/moxi)

Start commit: `7ec2729be9eb6c5a9ff412049d4983009bf1a812` (merge of `unit-words`).
Branch: `claude/cloud-dw-b2-module-facts`. Build commit `573b8cbf5427abfdd6ce64cd0c08386f06feb5c2`.

Every point was built. Nothing in the start commit already did any of it. No point clashed with the code.

## What was built, file by file

- `src/moxi/modules.py`
  - `SHORT_SUMMARY` goes after `SUMMARY` and `SHOWN_ON` after `PAGE`. The order is the same in the module docstring, `KNOWN`, `Found` (its `_fields` and its annotations) and `_CHECKS`.
  - `SHORT_SUMMARY` defaults to `""` and is checked by the existing `_summary` (one non-empty line, no length limit).
  - `SHOWN_ON` defaults to an empty read-only table. The new `_shown_on` checks it: each key must pass `names.is_module_name` and each value must be `_one_line`. Anything else gives the reason `has SHOWN_ON = …; it must be a table of module names to one non-empty line each`.
  - `CORE_SHORT_SUMMARY = "the core every module builds on"` is added and listed in `__all__`.
  - The docstring says neither name needs a raised `ANNOUNCES`. `ANNOUNCES` stays 6.
- `src/moxi/catalogue.py`
  - `Entry` takes a new keyword `requires`: a tuple, or None for unknown (the default). Equality, hash and repr carry it. The repr shows `requires=` only when it is not None, the same way `unreleased=True` shows only when set.
  - `parse` reads a row's `requires`. It refuses a value that is not a list of module names (reserved names are refused too, as for a row's `name`), a name given twice, and the row's own name.
  - The walk is `Catalogue.brings(name, installed)`.
  - The docstring is updated.
- `src/moxi/catalogue.toml`: `version = 15`, a head comment for `requires`, and a sorted `requires` on every row, as in the table.
- `src/moxi/cli.py`
  - `describe` returns `short_summary` at the top level, and its docstring is updated.
  - `_available` builds the set of installed names (every scanned state except absent) and adds `brings` to each row.
  - The text output is unchanged. `required_modules` is not used, since the walk doesn't need it.
- `tests/conftest.py`: `_released_catalogue` now carries `requires=e.requires`.
- `README.md`
  - The section "A module's announcement" now covers both names and says neither needs a raised schema.
  - The `moxi modules` bullet now covers `short_summary`, `shown_on`, `requires` and `brings` (null for unknown). The new sentences were added after the bullet's last line, so no existing line was rewrapped.
- `CHANGELOG.md`: one bullet directly under `## Unreleased`, which names catalogue version 15.

No other source files were needed.

## The `requires` table against each pyproject

I compared it once with a script outside the repo. It reads each `packages/<module>/pyproject.toml` `[project] dependencies` (extras and the core left out). All 26 rows match the table, so nothing differed.

## Tests added or changed

**tests/test_announcement.py**
- New:
  - `test_short_summary_and_shown_on_default_to_empty`
  - `test_short_summary_and_shown_on_are_read_into_found`
  - `test_shown_on_is_read_only`
  - `test_short_summary_and_shown_on_need_no_raised_schema` (schema 1)
  - `test_a_long_short_summary_loads` (200 characters)
  - `test_shown_on_may_name_a_module_nobody_knows`
- 16 new rows in `test_a_new_name_of_the_wrong_shape_is_broken`:
  - `SHORT_SUMMARY`: empty, blank, two lines, a number, None.
  - `SHOWN_ON`: a list, a string, the keys `Repo`, `moxi-repo` and 3, and the values empty, blank, two lines, 3 and None.
- Claims that changed:
  - `test_known_holds_every_name_once_in_order` now pins the first 12 names with `SHORT_SUMMARY` fifth, pins `SHOWN_ON` right after `PAGE`, and pins the count at 31 (it was 29).
  - `EVERY_NEW_NAME` gains both names, and `test_a_module_with_every_new_name_loads` asserts them.
  - `test_today_s_ten_names_load_with_every_new_field_empty` also checks `shown_on` and `short_summary`.

**tests/test_cli.py**
- New:
  - `test_modules_json_gives_the_core_s_short_summary_at_the_top` (also pins the top-level keys)
  - `test_modules_json_gives_each_module_s_short_summary_and_shown_on` (declared and not)
- Claim that changed: `test_modules_json_describes_each_module` gains `"short_summary": ""` and `"shown_on": {}`.

**tests/test_catalogue.py**
- New:
  - `test_each_shipped_row_says_what_it_requires_sorted_and_listed`
  - `test_requires_is_read_and_missing_differs_from_empty`
  - `test_requires_may_name_a_module_the_catalogue_does_not_list`
  - `test_an_entry_s_equality_hash_and_repr_carry_requires`
- 6 new refusal rows in `test_a_catalogue_that_does_not_check_is_refused`: a string, `Turns`, 3, `install`, a name twice, the row's own name.
- New `brings` tests:
  - `test_brings_follows_a_chain_of_three`
  - `test_brings_leaves_out_what_is_installed`
  - `test_brings_is_sorted_and_counts_each_module_once`
  - `test_an_installed_module_brings_nothing`
  - `test_brings_is_unknown_at_the_first_step_and_further_along`
  - `test_an_unknown_behind_an_installed_module_does_not_matter`
  - `test_brings_is_unknown_when_the_way_reaches_a_name_not_listed`
  - `test_a_loop_in_the_rows_ends_the_walk`
- New tests through the command:
  - `test_available_says_what_each_install_would_bring`: against the shipped catalogue, notes brings repo, secrets and turns; with turns installed, repo and secrets.
  - `test_a_broken_module_counts_as_installed`
  - `test_available_brings_null_where_a_row_is_unknown`
- Claims that changed:
  - `test_the_shipped_catalogue_lists_every_first_party_module` pins 15 (was 14).
  - `test_available_as_json` gains `"brings": []`.
  - `test_an_entry_is_frozen` also refuses setting `requires`, and its equality now passes `requires=entry.requires`, since the shipped rows carry one.

**Red without the rule.** I checked by mutation and then reverted each change:
- Dropping the module-name check in `_shown_on` turns its key rows red.
- Dropping the stop at installed modules in `brings` turns five `brings` and command tests red.
- Dropping the own-name refusal turns its row red.

No test was removed, loosened or skipped.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12)

| Run | Result | Wall time |
|---|---|---|
| moxi: announcement, catalogue, cli, modules, install, contract | 488 passed, 4 skipped, 1 failed (the KNOWN order pin, before I updated it), then all green | ~10 s |
| moxi whole suite, part 1 (`test_[a-m]*`) | 2444 passed, 63 skipped | 59 s |
| moxi whole suite, part 2 (`test_[n-z]*`) | 4939 passed, 138 skipped | 71 s |
| moxi-dev: `test_contract_rules`, `test_new`, `test_release` | 253 passed | 2 s |
| ui: `test_snapshot` | 113 passed, 1 skipped | 23 s |
| fleet: `test_belt` | 5 passed | 7 s |
| cloud: `test_script` | 40 passed, 1 failed (see Failures) | 19 s |
| rounds: `test_module` | 16 passed | 1 s |
| `moxi-dev check --static` | exit 0 | 192 s |
| `moxi-dev check --only lint` | lint fail in moxi-dev only, from the known `_wmi` DEP001 in `packages/moxi-dev/tests/test_kit.py`; moxi and every other package pass | — |

The whole moxi suite is 7383 passed and 201 skipped. No test I added waits on time, a process or a socket, so no five-times runs were needed.

## Failures

- cloud `tests/test_script.py::test_odd_values_and_names_arrive_byte_for_byte[--]`: a value of `--` reaches `moxi config set`'s argument parser. It fails the same way at the start commit, with my changes stashed. It is not caused by this work.
- The `_wmi` lint finding is known for this sandbox.

## Decisions

1. **An explicit empty `SHORT_SUMMARY` is refused**, as an empty `SUMMARY` is (minor). It uses the same check. A module that writes `SHORT_SUMMARY = ""` is broken with the reason, and leaving the name out gives `""`. Nothing is closed off.
2. **An installed module ends the walk** (minor). Its own row isn't followed, so an unknown or unlisted name behind it doesn't make `brings` null, and an installed module's row gives `[]`. A person sees a definite answer wherever what is installed already covers the unknown part.
3. **A broken module counts as installed** (minor). It is left out of `brings`, and its own row gives `[]`. It is installed, just not working, and reinstalling it is the doctor's matter, not the listing's.
4. **A `requires` name outside the catalogue is not refused** (minor). `parse` takes it, and the walk reads it as unknown, so `brings` is null when the way reaches it. A catalogue that names a module before that module's row exists still loads.
5. **`SHOWN_ON` may name a module nobody knows** (minor). Only the spelling is checked, not whether the module is installed or exists. Each reader decides what to do with such a key.

The code didn't force any other choice. Two smaller choices:
- `requires` refuses reserved names (`install` and the like), the same way the catalogue refuses them as a row's `name`. A reserved name is "no module name" there.
- `SHOWN_ON` keys are checked with `is_module_name` only, as asked.

## Choices

- I put the walk on `Catalogue` as the method `brings(name, installed)`, rather than as a free function, because it reads that catalogue's entries.
- `Entry`'s repr shows `requires=` only when it is not None, the same way `unreleased=True` is shown.

## For a later change (not mine; in packages/moxi-dev)

- `moxi-dev new` prints the line to add to the catalogue (`src/moxi_dev/new.py`, the last print of `main`). It should name `requires`.
- The release step says what a missing row needs (`catalogue_problems` in `src/moxi_dev/release.py`). It should name `requires` too.
- Two checks belong there: one that compares a row's `requires` with the package's own dependencies, and one that holds `SHORT_SUMMARY` to 48 characters with no full stop.
- ui's page reads the listing's rows by key and drops `brings` until it is taught to show it.

## Owed

- Open, for the lead: run the changed test files (`tests/test_announcement.py`, `tests/test_catalogue.py`, `tests/test_cli.py`, `tests/conftest.py`) on Windows and macOS. Nothing in them depends on Linux.

## Deploy steps

None: no config, settings or store migration.

## Before the local checks

- Running at the same time as this build, the other build touches `README.md` (the `moxi doctor` bullet) and `CHANGELOG.md` (its own bullet under `## Unreleased`). This build changed only the section "A module's announcement", the `moxi modules` bullet (sentences added after its last line) and one new bullet under `## Unreleased`.
- The catalogue's version is the only number raised.

## Scan

`moxi publishing scan --ci --rev HEAD --from 7ec2729be9eb6c5a9ff412049d4983009bf1a812 .` is run after this report is committed. Its exit code is given in the final message. My own read of `git diff 7ec2729be9eb..HEAD` found no home path, machine name, user name, token or key.
