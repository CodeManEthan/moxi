# Cloud report: install source fixes

Start commit: `7176ebe6f` (the first build). Build commit: `87fbf6c9c`, on top of it.

## What changed

### Item 1: one write records every tree (major)

The form I chose: `--repo`, `--branch` and `--paths` belong to the `--root` that comes
before them, so each `--root` starts a new source:

    python -m moxi.source write \
        --root ~/src/moxi --branch main --paths packages/moxi pyproject.toml uv.lock \
        --root ~/src/addons --branch main --paths addon

- `packages/moxi/src/moxi/source.py`
  - `main`: two argparse actions. `_RootAction` starts a new source dict. `_PerRootAction`
    sets `repo`, `branch` or `paths` on the latest source, or holds it in `leading` until
    the first `--root` appears.
  - The one-root form works as before, in either order: options given before a single
    `--root` apply to it.
  - The command exits 2 in two cases: an option comes before the first `--root` when there
    are several roots, or one option is given twice for the same root.
  - The `write` subcommand's help and the module docstring describe the form and the
    subfolder rule.
  - `build(roots, ...)`: each entry of `roots` is a path, or a mapping with `root` and any
    of its own `repo`, `branch` and `paths`. The keyword `repo`, `branch` and `paths` fill
    in whatever an entry leaves out.
  - `source_of` still refuses a root below the top of its checkout. Its message now adds:
    "give the top as the root and the subfolder as one of its paths". Paths stay relative
    to the checkout top.
- `packages/moxi/README.md`: a paragraph with the example and the subfolder rule.
- `packages/moxi/CHANGELOG.md`: the same in the `moxi.source` entry.

### Item 2: the record's file mode (minor)

- `source.py`:
  - `_mode_for(path)` gives the old record's mode (`stat.S_IMODE`), or `0o666 & ~umask`
    when there is no old record.
  - `_umask()` reads the umask by setting it and putting it straight back.
  - `write` chmods the temp file to that mode before `os.replace`.
- README and CHANGELOG mention it.

### Item 3: `source` in moxi-dev's core modules (minor)

- `packages/moxi-dev/src/moxi_dev/contract.py`: `"source"` added to `CORE_MODULES`. The set
  isn't sorted overall, so it went in the sorted position among its neighbours, before
  `"store"`.
- `packages/moxi-dev/tests/test_contract_rules.py`: added to the set that test pins. This
  is the only test that pins it; `test_lint.py` reads the constant itself.
- `packages/moxi-dev/CHANGELOG.md`: one line.
- The names check passes with `source` now in its surface, so `source.py` needed no change
  for it.

### Item 4: row order test (note)

`test_the_doctor_run_holds_the_row_on_module_moxi` now writes a `setup.json` holding `[]`
so that a setup versions row appears. It then asserts that the row just before
`install source` is (`moxi`, `setup versions`).

### Item 5: blank lines (note)

`doctor/_run.py` now has two blank lines between `source_row` and `_command_word`.

## Tests added (`packages/moxi/tests/test_source.py`)

- New fixture `second`: an upstream repo on branch `release` with `addon/` (installed) and
  `other/` (not installed), plus a clone of it.
- `test_each_root_takes_its_own_repo_branch_and_paths`: the CLI writes two sources whose
  repos, branches (`side` and `release`) and paths all differ. Reading the record back
  gives each source exactly as given.
- `test_a_root_given_no_options_takes_its_own_defaults`: options given for the first root
  don't leak into the second.
- `test_one_root_takes_its_options_before_it_too`: the one-root form with the options
  before `--root` still works.
- `test_an_option_with_no_root_of_its_own_or_given_twice_is_refused` (3 cases): exit 2, and
  nothing is written.
- `test_build_takes_a_mapping_per_root`: the per-root mapping form of `build`.
- `test_behind_of_a_second_source_counts_only_commits_that_touch_its_paths`: `behind` on
  the second source counts the commit under `addon/`, not the one under `other/`, and
  gives the oldest commit's time.
- `test_the_record_takes_the_umask_s_mode_and_keeps_an_old_one`: skipped on Windows.
  - Under umask 022 the mode is 0644.
  - An old record's mode 0640 is kept.
  - After removing the record, umask 027 gives 0640.
  - The umask is unchanged after each write.
- Replaced `test_repo_branch_and_paths_take_one_root`, which tested the rule item 1
  removes.

## Suites (run as a non-root user)

| Suite | Passed | Failed | Skipped | Wall time |
|---|---|---|---|---|
| `packages/moxi`, `-n 4` | 5585 | 2 | 163 | 67 s |
| `packages/moxi-dev`, `-n 4` | 2479 | 0 | 17 | 53 s |
| `test_source.py` alone | 38 | 0 | 0 | — |

`test_source.py` five times under `-n 2` (its tests run git processes): 38 passed each
time, in 9.6 s, 15.8 s, 1.5 s, 1.7 s and 2.3 s.

Static checks: `moxi-dev check --only` refs, names, ruff, renames, pronouns, machine and
times all exit 0.

## Failures

The two moxi failures are this sandbox's, not the change's:

- `test_units_systemd.py::test_systemd_analyze_verifies_every_generated_file`
- `test_units_systemd.py::test_systemd_analyze_reads_the_path_line`

Both fail because `systemd-analyze` prints "Failed to connect to system bus" and there is
no systemd in the container. Both fail the same way on `7176ebe6f` with my change stashed.

## Scan

`moxi publishing scan --ci --rev HEAD --from 7176ebe6f .`:

- The first run exited 3. Its one hit was `message line 22, session-link: Claude-Session: <session link>` in the build commit's message.
- I removed that line from the message (the first build's message carries none) and committed again.
- The run after that exited 0, with no output beyond uv's build lines.

My own read of `git diff 7176ebe6f..HEAD` found no home path (only the example `~/src/...`), machine name, user name, token or key.

## Decisions left open

- Option order with several roots (minor): an option given before the first `--root` is
  refused rather than applied to every root. This forecloses nothing, since a shared
  default can be added later.
- `build()` mapping form (minor): the keyword `repo`, `branch` and `paths` fill in what a
  mapping leaves out. This matches the old keyword behaviour for plain paths.
- Reading the umask (minor): `_umask()` sets and restores it, which is not thread-safe for
  the instant it takes. That is fine for the CLI and for single-threaded callers.

## Deploy steps and notes for the lead

- No config or settings to deploy.
- A caller that records a two-source environment changes its `write` call to the per-root
  form shown above.
- The two systemd tests above will pass on a machine with a user systemd.
