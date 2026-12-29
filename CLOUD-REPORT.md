# B1 build: the 4 small fixes of moxi-dev

Branch `claude/cloud-build-fxd1-b1`, from base 5de951b9426803350347e05169db523fd9cf1114. There
were no earlier slices: `git log 5de951b..HEAD` was empty at the start, and the round folder held
no b1-build.md. Every fix is in `packages/moxi-dev`.

## B1: the 4 fixes of small-fixes.md

Each fix is one commit, pushed once its tests were green. Each commit also has a bullet at the top
of `packages/moxi-dev/CHANGELOG.md`'s `## Unreleased`. CONTRIBUTING.md asks for one with every change
to a package, so that file is outside the files each fix names.

| fix | result | commit |
| --- | --- | --- |
| moxi-dev-remove-tree-chmods-above-its-root | made | 1b7e2013 |
| scoped-check-misses-services-page-when-a-module-changes-its-declared-timers | made, with a list of other readers that were not added | 4c36fadf |
| moxi-dev-timing-records-are-never-removed | made | 081ad6cc |
| shots-leaves-out-a-changed-render-test | made | ff08c803 |

### moxi-dev-remove-tree-chmods-above-its-root (1b7e2013)

- **What changed:** in `temp._remove_tree`'s retry, the walk over the parents now runs only when
  the refused path is below the root (`start in current.parents`). When the root itself refuses,
  only the root gets owner read and write. The docstring says so.
- **Test:** `test_remove_tree_adds_bits_to_nothing_above_its_root` in `tests/test_timed_schedule.py`.
  It patches `os.chmod`, `os.rmdir` and `os.unlink` and records each chmod:
  - a refused file below the root gives chmods on the file, `sub` and the root only;
  - a refused root gives exactly `[root]`;
  - a later run with nothing refused removes the tree.
- **Fails without the fix:** yes. The recorded chmods then include `tmp_path` and every folder above
  it.
- **Results:** `test_timed_schedule.py` 116 passed. Names and ruff are clean.

### scoped-check-misses-services-page-when-a-module-changes-its-declared-timers (4c36fadf)

- **What changed:** `check.touch` treats a member's announcement, `packages/<p>/src/<name>/module.py`,
  as touching the member plus `DECLARATION_READERS = ("services",)`.
  - This holds in the touched pick and in the dependents' pick.
  - In the dependents' pick, services' own dependents follow as usual.
  - services declares browser tests, so its suite runs with them (`WITH_BROWSER`), and CI's
    browser job for services runs too.
  - The check's module docstring and README, and `touch`'s docstring, say so.
- **`tools/ci/pick.py` is unchanged.** It takes the packages from `moxi-dev check --pick
  --with-dependents` and copies none of its rules, so CI picks services through `touch`.
- **Tests,** in `tests/test_check.py`:
  - two rows in `PICK_TABLE`: rounds' `module.py` picks `rounds, services`, and the closure of both
    with the dependents; any other rounds file picks rounds alone;
  - `test_every_module_announcement_picks_the_declaration_readers_by_both_rules`, which walks every
    `packages/*/src/*/module.py` of the real workspace.
- **Fails without the fix:** yes, both fail.
- **Results:** `test_check.py` + `test_ci_pick.py` 419 passed. Names, refs and ruff are clean.
- **Other readers of module declarations, not added (a decision, below).** Each one's tests also
  read every installed module, so each has the same gap:
  - the core (`packages/moxi`): doctor, config, units, install. Its tests that read every
    installed module are `tests/test_announcement.py`, `test_doctor_terminal.py`, `test_install.py`,
    `test_modules.py` and `test_hook_path.py`.
  - ui: its rail, settings and panels. `tests/test_browser_settings.py` lists every installed
    module's config keys. `test_browser_panels.py`, `test_browser_home*.py`, `test_browser_modules.py`
    and others call `modules.scan()`, though most of them leave the other modules out.
  - files that call `modules.installed()`/`scan()` in other packages:
    - cache: `test_browser_questions.py`, `test_browser_others.py`
    - comms: `test_browser_project_facts.py`, `test_browser_home_desk.py`, `test_reserved.py`
    - fleet: `test_belt.py`
    - launcher: `test_browser_home_*.py`
    - rounds: `test_browser_page.py`, `test_browser_round.py`, `test_browser_home_questions.py`
    - repo and projects: their page kits

  I did not read them all to see whether they draw real declarations or fakes.

### moxi-dev-timing-records-are-never-removed (081ad6cc)

- **The readers, read first:** there are two, and both read the newest record they can use.
  - `durations.against_main` reads the newest record on `main`, from the merge base back, that has a
    comparable package.
  - `precheck._latest_duration` reads the newest record on HEAD's line that holds the package, to
    plan shards.
  - Nothing reads old records on purpose. An older record only stands in for a missing newer one,
    and both readers fall back when they find none (no delta, one shard).
- **What changed:** `durations.keep` calls `remove_old` under the records' lock after each write.
  - It keeps the newest `KEPT_RECORDS = 50` by last write, the record just written always among
    them, and removes the rest.
  - A removal that is refused (on Windows, a record another check has open) is skipped until a
    later write.
  - There is no new setting, because no reader needs old records.
  - The module docstring and the README (the check's last-line paragraph) say what is kept.
- **Tests,** in the new `tests/test_durations.py`:
  - `test_a_write_past_the_bound_removes_the_oldest_record`: the 51st write removes the oldest; a
    record written again counts as new; no part file is left.
  - `test_the_record_the_comparison_reads_stays_and_an_older_one_goes`: in a real git repo, the
    older ancestor record on main goes once the bound is passed. The newest one stays, and
    `against_main` still gives its delta from it.
- **Fails without the fix:** yes, both fail.
- **Repeats:** the tests depend on file times (set with `os.utime`), so I ran them five times under
  `-n 2`: 5 of 5 passed.
- **Results:** `test_check.py` + `test_precheck.py` + `test_durations.py` 446 passed. Names, refs
  and ruff are clean.

### shots-leaves-out-a-changed-render-test (ff08c803)

- **What changed:** `shots.is_render_test_path(root, path)` is true for a `.py` file under
  `packages/<p>/tests/` whose text at HEAD (the checkout) holds a `render` mark.
  - It uses the same pattern `_has_render_test` already uses.
  - `_take` adds such paths to the page paths, so the package's render tests run just as for a
    changed page path.
  - This includes ui, the fix's own example: a changed ui render test names ui and takes no
    shared-kit sample.
  - A deleted render test names nothing.
  - The module docstring and the README section are updated.
- **Tests,** in `tests/test_shots.py`:
  - `test_a_changed_test_file_is_page_code_only_while_it_holds_a_render_mark`
  - `test_a_changed_render_test_shoots_its_packages_pages_as_a_changed_page_does`, where a plain
    test change and a deleted render test name nothing
  - `test_a_changed_render_test_of_ui_shoots_ui_and_takes_no_sample`
- **Fails without the fix:** yes, all 3 fail.
- **Results:** `test_shots.py` 18 passed. Names, refs and ruff are clean.
- **Deploy step for the lead:** rounds runs the render step only when a change matches
  `render.paths` in the operator's config, and the README's example lists no `tests/` path. For a
  change that touches only a render test to reach `moxi-dev shots`, the operator's
  `[projects.moxi.render] paths` needs a tests glob, such as `"packages/*/tests/**/*.py"`. That is
  config, so I did not change it; I also did not change the README's example.
- **Limit:** a file that gets its render mark only through an imported `MARKS` tuple (services'
  `browser_kit` style) is not seen. `_has_render_test` has the same limit.

### What the hand-in runs found

- **Whole moxi-dev suite,** plain, `-n 2`: 3297 passed, 18 skipped, in 217 s. It was run detached,
  so no claude process was above it.
- **moxi-dev's browser tests,** `-m browser`, Chromium: 2 passed.
- **`moxi-dev check --static`:** exit 0, with tags, refs, names, ruff, release, pronouns, machine,
  times, reads and starts passing. Local `main` was moved to the base for this run and put back
  afterwards; it was local only and never pushed.
- **`moxi-dev check --only lint packages/moxi-dev`:** exit 1. deptry reports `tests/test_kit.py:960`
  `DEP001 '_wmi'`. It is just as red at the base 5de951b (run in a worktree of the base), and this
  build does not touch `test_kit.py`. I left it: it is not in the files of any fix.

## Decisions the fixes left open

- **Which readers of module declarations come in** (scoped-check fix). Weight: medium. Only services
  is added. Adding the core would make every `module.py` change a whole check under
  `--with-dependents`, since every package depends on the core. ui's browser suite is the costliest
  there is. The others are listed above. Nothing is foreclosed: adding to `DECLARATION_READERS` is a
  one-line change.
- **The bound on durations records:** the newest 50 by last write, with no age bound and no setting.
  Weight: low to medium. At the largest size seen (17 MB) that is about 850 MB at most. A package
  checked rarely may lose its only record, and then it gets the readers' fallback. Nothing is
  foreclosed: the count is one constant, and a setting can come later if a reader needs one.
- **`render.paths` for test files:** this is left to the lead and operator, as a deploy step
  (above).

## The cloud session

- **The notes copy:**
  - It is at `/home/user/moxi-notes`, beside the moxi checkout: 741 MB, 35,582 files. I cannot tell
    how long the clone took.
  - **Read in it:** `notes/designs/fixes-moxi-dev-1/`:
    - `cloud-prompt-b1.md`
    - `brief-b1-build-1.md`
    - `base-b1-1.md`
    - `small-fixes.md`
    - `lead-notes.md`
    - `slices-b1.txt`
    - `round-note.md`

    I also ran a grep (not a whole read) of `notes/designs/fewer-install-questions/lead-notes.md`,
    the `see:` link of the first fix. It is there, but its `#b6-tracker` anchor is not found by
    that name, and the fix's text was enough without it.
  - **Not read:** `queue-fxd1-b1-vb1.md`, the verify brief, which is not this role's.
  - **Not there:**
    - the `comms:` messages the fixes cite (3); I went on from each fix's text;
    - b1-build.md and earlier build reports (there were none);
    - the commit and module-shaping skills.

    I could go on without each of them.
- **What this session could not do that a builder on the lead's computer does:**
  - It ran none of the moxi rounds commands (claim, next, check, merge-target, finish, switch).
    There is no switch to record.
  - It had no mini-2 or mac-1, so there are no Windows or macOS runs.
  - It ran no `moxi repo rules` commit step and wrote no Commit-Check trailer. Each commit ends with
    `[skip ci]` instead.
  - It had no skills. Without the commit skill I followed CONTRIBUTING.md and the `git log` style:
    a `moxi-dev:` subject and a plain body. Without module-shaping: the only new public names are
    `DECLARATION_READERS`, `KEPT_RECORDS`, `durations.remove_old` and `shots.is_render_test_path`,
    all in moxi-dev, next to the code that uses them.
  - It ran no Firefox or WebKit runs, no render set, and looked at no picture.
- **Installed or worked around:**
  - The queue ref `ci/queue-5de951b94268-1111` was gone, so I fetched the commit by its sha (under
    1 min).
  - uv `native-tls`, the `checker` user, uv and the CA bundle copied, the checkout chowned, and
    safe.directory set (about 1 min). tini through apt (about 1 min).
  - Playwright asks for Chromium revision 1248, and only 1243 is preinstalled. I symlinked
    `chromium-1248` and `chromium_headless_shell-1248` under `/home/checker/.cache/ms-playwright`
    to `/opt/pw-browsers/*-1243` (about 1 min).
  - `--static` reads `main`, and the local `main` was older than the base. I moved it to the base
    for that one run and put it back.
  - The session's 120-s tool limit moved one names/refs run into the background, and I waited for
    it.
  - A worktree of the base, for the lint comparison, was made under `/home/checker/scratch` and
    then removed.
- **Times (UTC):** the first command was at 19:11:18. The last push is this report's commit, at
  about 19:46.
  - Test and check runs took about 15 min of the roughly 35 min of wall time: the suite 3.6 min,
    `--static` 3.2 min, names/refs runs about 5 min, file runs about 3 min.
- **Tokens,** from this session's transcript
  (`/root/.claude/projects/-home-user/789ddfcd-3447-5dc9-aa52-3aca2e313971.jsonl`), taken at
  19:43:35 UTC: input 174, cache read 10,180,450, cache creation 136,242, output 37,232, over
  92 requests.

## Hand-in

state: done
left: Windows run of the changed test files (mini-2): uv run --locked python -m pytest packages/moxi-dev/tests/test_timed_schedule.py packages/moxi-dev/tests/test_check.py packages/moxi-dev/tests/test_durations.py packages/moxi-dev/tests/test_shots.py -n 2 -p no:cacheprovider
left: macOS run of the same (mac-1): uv run --locked python -m pytest packages/moxi-dev/tests/test_timed_schedule.py packages/moxi-dev/tests/test_check.py packages/moxi-dev/tests/test_durations.py packages/moxi-dev/tests/test_shots.py -n 2 -p no:cacheprovider
left: on Windows, the refused-root test against Windows' own rmtree path (shutil's non-fd walk), with the root held: uv run --locked python -m pytest packages/moxi-dev/tests/test_timed_schedule.py -k "remove_tree" -n 2 -p no:cacheprovider
left: Firefox run of moxi-dev's browser tests: uv run --locked python -m pytest packages/moxi-dev/tests -m browser --ui-browser firefox -n 2 -p no:cacheprovider
left: WebKit run of the same on macOS: uv run --locked python -m pytest packages/moxi-dev/tests -m browser --ui-browser webkit -n 2 -p no:cacheprovider
owed: the scoped check at the tip, moxi rounds check moxi/fixes-moxi-dev-1 B1 --wait, sent by the lead or the queue
owed: the render step at the tip, as the finish needs it (no page's files change in this build)
owed: the deploy step, to add a tests glob (such as "packages/*/tests/**/*.py") to the operator's [projects.moxi.render] paths so a change only to a render test reaches moxi-dev shots
owed: the lint red at tests/test_kit.py:960 (DEP001 '_wmi'), red at the base too, is for whoever owns that file

All 4 fixes are made, one commit each, in `packages/moxi-dev`. The changed test files for the
lead's Windows and macOS runs are `packages/moxi-dev/tests/test_timed_schedule.py`,
`tests/test_check.py`, `tests/test_durations.py` (new) and `tests/test_shots.py`. The brief has the
builder finish, but the lead queues the finish; I did not run `moxi rounds finish`.
