# Cloud report: browsers, the empty module package

## Start commit

f2588ee6f03c6c32cb49a02d2140dbdeb0f410ea (present after the fetch; the clone was shallow, so
`git fetch --unshallow origin` ran once). The start commit held no `packages/browsers` and no
part of this work, so everything below was built here; nothing in it conflicted.

## What was built (one commit, 16 files)

Written by `moxi-dev new browsers --summary ... --core-range ">=0.1.15,<0.2"`, then read
against the rules and against packages/remote's first commit (b9c0dadc5):

- `packages/browsers/.gitignore`, `LICENSE`: as the scaffold wrote them (same as remote's).
- `packages/browsers/pyproject.toml`: as the scaffold wrote it. Version 0.1.0;
  `dependencies = ["moxi>=0.1.15,<0.2"]` only; entry point
  `browsers = "moxi_browsers.module"`; no console script; dev group `pytest`, `moxi-dev`;
  the three operating-system classifiers; no "Environment :: Console"; no
  `[project.optional-dependencies]`.
- `packages/browsers/conftest.py`: loads `moxi_dev.testing` (the test fence).
- `packages/browsers/src/moxi_browsers/__init__.py`: empty.
- `packages/browsers/src/moxi_browsers/module.py`: rewritten by hand from the scaffold's.
  `INTERFACES = frozenset()`, `API`, `CLI`, `SETTINGS`, `SETUP`, `SEGMENT` None, `OPTIONAL`,
  `GATED`, `INTERNAL_ENV` empty, `SUMMARY` the catalogue's text. Its docstring says it offers
  nothing (the scaffold's "nothing yet" was dropped, since a docstring says what the code does
  now; it also gained "no setting"). The summary string was wrapped to the line length.
- `packages/browsers/tests/test_contract.py`: `moxi_dev.contract.check` over the package,
  no finding expected.
- `packages/browsers/README.md`: heading, summary, and one sentence: this version registers
  the module with Moxi and has no command or setting. No relative link.
- `packages/browsers/CHANGELOG.md`: `# Changelog`, `## Unreleased`, one bullet saying the
  package is added, registers the module and offers no command or setting.
- `pyproject.toml` (root): `"packages/browsers",` at the end of `members` and
  `moxi-browsers = { workspace = true }` at the end of `[tool.uv.sources]` (scaffold);
  `not-ready = ["moxi-browsers"]` by hand; `ready` and `full-jobs` unchanged. No existing
  line was re-sorted.
- `uv.lock`: written by `uv lock` alone. The diff is the new manifest member and the new
  `moxi-browsers` package entry, placed before `moxi-cache`; nothing else moves (see "Before
  the local checks" on the uv version).
- `README.md` (root): the `packages/browsers` row between `packages/moxi` and `packages/cache`.
- `packages/moxi/src/moxi/catalogue.toml`: a `browsers` entry before `cache`, with
  `unreleased = true`; `version` 13 -> 14.
- `packages/moxi/tests/test_catalogue.py`: the pinned version is 14 and "browsers" heads the
  names list (the list was re-wrapped to keep its lines short).
- `packages/moxi/CHANGELOG.md`: a first bullet under `## Unreleased`: the catalogue lists
  browsers, the module for the browser profiles your agents may use, marked `unreleased`,
  at catalogue version 14.
- `tools/ci/pick.py`: "browsers" after "remote" in `GROUPS["group-3"]`. No workflow file
  changed.

No `renames.tsv` row was needed.

## Tests added or changed

- `packages/browsers/tests/test_contract.py` (new): the package keeps the module contract
  (names, imports, declared dependencies, extras, `MOXI_` variables, no `moxi` console
  script); it finds nothing.
- `packages/moxi/tests/test_catalogue.py::test_the_shipped_catalogue_lists_every_first_party_module`
  (changed): the shipped catalogue is version 14 and lists browsers.
  `test_a_module_on_the_not_ready_list_is_marked_unreleased` (unchanged) now covers
  moxi-browsers, which is on the not-ready list and marked; it passes.

## Suites run (Linux, as a non-root user, Python 3.12, `-n 4`)

| suite | result | wall time |
|---|---|---|
| packages/browsers, whole suite | 1 passed | 2 s |
| packages/moxi, whole suite | 6352 passed, 2 failed, 182 skipped | 109 s |
| packages/moxi-dev: test_workflows, test_ci_pick, test_release, test_listing, test_new | 313 passed | 12 s |
| `uv lock --check` | pass | - |
| `moxi modules`, HOME and every XDG folder in a fresh temporary folder | lists `browsers  moxi-browsers 0.1.0  present`, not broken | - |
| `moxi-dev check --static` | exit 0: tags, refs, names, ruff, renames, release, pronouns, machine, times, reads all pass | 382 s |
| `moxi-dev check --only lint` | browsers and moxi pass; exit 1 on moxi-dev only (below) | 49 s |

No test added here waits on time, a process or a socket, so no five-times runs apply.

## Failures and their causes (all this sandbox's)

- packages/moxi `tests/test_units_systemd.py::test_systemd_analyze_verifies_every_generated_file`
  and `::test_systemd_analyze_reads_the_path_line`: `systemd-analyze` says "Failed to
  connect to system bus" because the container runs no system bus. Both fail the same way
  at the start commit in a clean worktree, so they don't come from this change.
- `moxi-dev check --only lint`: deptry reports `tests/test_kit.py:868 DEP001 '_wmi'` in
  packages/moxi-dev, which this change doesn't touch. `_wmi` is a Windows standard-library
  module that this Linux Python 3.12.3 doesn't list. It is the sandbox issue the brief
  names.
- `--only lint --base <commit>`: this moxi-dev refuses `--only` with `--base`
  ("--only cannot be combined with --full, --base or --finding"), so lint ran without
  `--base`, over every package.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from f2588ee6f03c6c32cb49a02d2140dbdeb0f410ea .`
The first run exited 3 with one hit, `session-link`, on the build commit's message: the
`Claude-Session:` trailer carrying this cloud session's claude.ai link, which the
provenance rules keep out of a public repo. The build commit was re-made without that
trailer (it keeps `Co-Authored-By` and its last line `[skip ci]`), and the scan over the
final two commits and the tree exits 0 with no hit.

My own read of `git diff f2588ee6f..HEAD` found no home path, machine name, user name,
token or key. The only email is the repository's standard `authors` line, which the
scaffold writes in every package.

## Decisions the design left open

- minor, forecloses nothing: the module docstring says "It offers nothing: no interface, no
  API, no command, no setting, no extra." The remote model's "nothing yet" was dropped, since
  a docstring says what the code does now.
- minor, forecloses nothing: the core CHANGELOG bullet calls browsers "the module for the
  browser profiles your agents may use" and claims no behaviour it doesn't have.
- minor: catalogue version 14, as the brief says, even if another unlanded change also
  takes 14. That is the lead's call at the merge.

## Deploy steps

None: no setting, no store, no migration, no environment variable.

## Before the local checks

- uv version: this sandbox's uv 0.11.32 rewrote `uv.lock`'s `revision = 5` as
  `revision = 3`, and so did 0.12.19 (CI's pin). The lock was written with uv 0.14.0, which
  keeps `revision = 5`, so the lock diff is the new member and nothing else. A local
  `uv lock` with an older uv may rewrite that line.
- Owed on Windows and macOS (not run here): packages/browsers/tests/test_contract.py,
  packages/moxi/tests/test_catalogue.py, packages/moxi-dev/tests/test_workflows.py,
  packages/moxi-dev/tests/test_ci_pick.py.
