## Fix pass (lnh-b4-f2)

The fix pass for the two open findings of `recheck-b4-lnh-b4-f1.md`, L16 and L20, made in
a cloud session on branch `claude/cloud-build-lnh-b4-f1-lnh-b4-f2` from
`fcd60c73aa6c7b69a4bd655996abb44ef8718946` (the first fix pass's tip; it holds the same
files as `1705547c3f` without the merge of `tests-date-clock-web`). Every run below was on
this cloud machine (Linux, 4 cores), as the non-root user `checker`, one pytest run at a
time, at most `-n 2`.

**Merge:** none. The prompt for this session forbids merging or fetching main, and the
brief's note says this fix takes no merge. Nothing new came in to touch a finding's code.

**Commit:** `03a955c67` ("launcher: the child value tests ask every key with a closed
list"), both findings in one commit. It changes two test files and nothing else:
`packages/launcher/tests/test_page_child_preset.py` and
`packages/launcher/tests/test_cli.py`. Nothing under `packages/launcher/src` changed:
every test made whole is green against the source as it stands, so no real gap showed
there.

### L16: every key with a closed list is asked, in both directions

In `tests/test_page_child_preset.py`:

- `closed_lists` no longer skips a key the start's whole preset holds (`if name not in
  base:` is gone). `start`, `context`, `delivery`, `lifetime` and `target` are tried like
  every other key, on each start, one value at a time on that start's whole preset.
- New helpers `takes_list(harness, name)` (a key's `KeySpec.kind`, or its catalog row's
  `type`, is `list`) and `given(harness, name, value)` (the value alone in a list for such
  a key). `closed_lists` and `refused_as_no_value` give every value through `given`, so a
  list-valued key (`target`) is tried with one word in a list, and so is `OUTSIDER`.
- Home's reverse direction in `test_every_value_the_child_check_takes_is_in_homes_child_form`
  now covers list fields too (it skipped `list` and `table`); a table field that shows
  values is red as "a table's values are on the form and not tried" instead of being
  skipped (none shows values today).
- New `NOT_ASKED` (a dict of key to reason; empty today) and new test
  `test_every_key_with_a_closed_list_is_asked_on_a_start[HARNESS]` (7 cases, one per
  harness that runs children): every `KeySpec` of `children.KEYS` and `children.REPORT_KEYS`
  with `values` is found by `closed_lists` on at least one start, or is named in
  `NOT_ASKED` with its reason. This is the test that goes red if a key is skipped again:
  with `if name in base: continue` put back it fails with
  `['context', ..., 'start', 'target']`; with `given` giving the bare value it fails with
  `['target']`.
- New `OPEN_LISTS`: wrapping list values showed one key, `report.checklist`, that refuses
  `OUTSIDER` and takes `assumptions` and `claims` yet is no closed list: it takes any
  `Heading: what to check` beside its built-in items (turns' `checklist_item`). It is named
  there with that reason and an example of the open form, and `closed_lists` leaves it
  out. The new test also asserts that the named example is taken on both starts, so the
  entry can't hide a closed list.

In `tests/test_cli.py`, `test_every_value_the_child_check_takes_is_printed_with_its_key`:

- Forward direction: every value `closed_lists` finds taken must be printed in the key's
  `values:` (now including the five keys).
- Reverse direction: for every key and report key the check takes on that start
  (`accepted`, minus `children.FORK_UNUSED` on a fork), every printed value must not be
  refused as no value of the key, also where `closed_lists` found none. Printed `true` and
  `false` are given to the check as booleans: done as text, the bool report keys and
  `tracker_access` were red on values that are right.

**Proof (the brief's five keys, Claude, both starts):** a probe test, removed before the
commit, patched Home's `pagehandlers.child_fields` (form) or the catalog's printed text
(`test_cli._printed`) to drop one value or add `bogus-value-q`, then called the two real
tests. Dropped values: `start` fork, `context` prompt, `delivery` with-prompt, `lifetime`
until-report, `target` slot.

| key | start | form drop | form bogus | catalog drop | catalog bogus |
|---|---|---|---|---|---|
| start | fork | red (`start: fork is taken, not on the form`) | red | red (`start: fork is taken, not printed`) | red |
| start | fresh | green, see below | red | green, see below | red |
| context | fork | green, see below | green, see below | green, see below | green, see below |
| context | fresh | red (`context: prompt is taken, not on the form`) | red | red | red |
| delivery | fork, fresh | red | red | red | red |
| lifetime | fork, fresh | red | red | red | red |
| target | fork, fresh | red (`target: slot is taken, not on the form`) | red (`target: bogus-value-q is on the form, refused as no value of it`) | red | red |

The red test is `test_every_value_the_child_check_takes_is_in_homes_child_form` for the
form and `test_every_value_the_child_check_takes_is_printed_with_its_key` for the
catalog. 34 of 40 mutations went red; the 6 green ones are each caught on the other
start: `context` is unused on a fork (it is asked on fresh, where all four go red), and
`fork` is no value a fresh start's preset takes (it carries `context`, which a fork
refuses), so dropping it goes red on the fork start. The same probe against the two
test files at the base: 7 of 40 red (only bogus values on Home's form, for start, context,
delivery and lifetime; never target, never the catalog).

### L20: the look-up test holds without projects and slots

- `test_a_look_up_of_a_module_not_installed_is_skipped_and_one_present_is_asked` now
  asserts only `"launcher" in names_of_modules()` (which still fails under the old
  `modules.known()` body, whose set is empty) and passes its own set,
  `{"launcher", "slots"}`, to `ask_help`, with `moxi.cli.main` patched to answer 0 as
  before. The rest of its asserts are unchanged.
- **Green without both extras:** a venv of its own (`UV_PROJECT_ENVIRONMENT`,
  `uv sync --locked --package moxi-launcher --no-dev`, then pytest, pytest-xdist and
  moxi-dev with `--no-deps`), holding only moxi, moxi-launcher and moxi-dev, tests run in
  place: `-k look_up` gave 3 passed. With the test file at the base, the same run gave 1
  failed (`assert {'projects', 'slots'} <= {'launcher'}`), 2 passed.

### Runs (all on this cloud machine, Linux)

- Touched tests while fixing: `test_page_child_preset.py -k "closed or value_the_child"`
  21 passed; `test_cli.py -k "value_the_child or look_up"` 17 passed.
- Whole plain suite of launcher, `-n 2`: **15225 passed, 14 skipped, 1 warning in
  1050.87 s** (the warning is a test that returns a value; it predates this pass). It
  includes `tests/test_contract.py`.
- `moxi-dev check --only names packages/launcher`: pass. `ruff check` on both files: pass.
- `moxi-dev check --static`: every step passes but `tags`, which fails only on
  `CLOUD-REPORT.md` (the finding ids of this cloud report, in a file that is the same at
  the base): `tags fail | refs pass | names pass | ruff pass | release pass | pronouns
  pass | machine pass | times pass | reads pass | starts pass | exit 1`.
- `moxi-dev check --only lint packages/launcher`: `sync pass | lint pass | exit 0`.
- Browser tests of launcher in Chromium, `-m browser -n 2`, five parts one after
  another (607 tests; the brief's four parts of at most 140 can't hold 607, so five):
  part 1 (agents, components, home_added, home_agent_names, home_asks, home_band,
  home_beside_usage, home_child_presets, home_clip, home_cloud) **140 passed in 514 s**;
  part 2 (home_address, home_fill, home_launch, home_launch_names, home_name) **135
  passed in 725 s**; part 3 (home_launches, home_line_seat, home_options,
  home_panel_feed, home_plus, home_preset_names, home_presets, home_recent_sessions)
  **134 passed in 540 s**; part 4 (home_preview, home_recents, home_running, home_sheet,
  home_steady, home_title, home_where, project_facts) **135 passed in 529 s**; part 5
  (phone_running, queue, queue_counts, slot, start_cost, title, tools) **63 passed in
  245 s**. Browser code is untouched by this pass; they ran because the brief asks for
  the touched package's whole suite.
- After part 3 two `moxi-launcher-job launch` processes that tests had started (homes
  inside that run's own temp root, not real state) outlived the run by a minute or two
  and kept its temp root from being removed; both ended by themselves, unkilled, and I
  removed that root by its exact path after the last part. Nothing of mine still runs.

Test files changed, for the runs on Windows and macOS:
`packages/launcher/tests/test_page_child_preset.py` and
`packages/launcher/tests/test_cli.py`.

No timed test was added or changed, so no five repeats were owed. Citations moved: none.
New tip: `03a955c67` (the code commit); the report commit sits on top of it.

**Decisions without the skill:** there is no commit skill and no `moxi repo rules` here.
I read CONTRIBUTING.md and `git log`, and wrote the message in the repo's style (`launcher:`
subject, plain body, last line `[skip ci]`, no trailers, no Commit-Check line). No
CHANGELOG entry: the change is to tests alone and changes nothing a user of the package
sees; the static check's release step passes. The new helpers take no bool by position and
add to no marked list.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the moxi checkout; 841M, 39969
  files outside `.git`. It was cloned before my first command (its `.git` was last
  touched at 20:53:42 UTC, four seconds before it); how long the clone took I can't tell.
- **Read in it:** `notes/designs/launch-helper/cloud-prompt-lnh-b4-f2-fix.md`,
  `cloud-brief-lnh-b4-f2-fix.md` and `recheck-b4-lnh-b4-f1.md` whole; `b4-build.md`, its
  headings and the first part of its section `Fix pass (lnh-b4-f1)`.
- **Named and not there:** the helper scripts `/home/jpluto/tmp/rl-checks/vm-suite.sh`,
  `vm-static.sh` and `/home/jpluto/tmp/queue-keeper/mini2-turn.sh` and the gate file
  `/home/jpluto/tmp/rl-checks/gate/no-lane-here` (named in the brief; not needed: the
  runs were made here as the prompt says); the comms messages the brief cites (not
  needed: I went on from the brief's text). The commits `9fde2a34ed`, `c897860564` and
  `1705547c3f` the brief names are not in this clone; the same repair is
  `cfe39feec..fcd60c73a` here, and I read its tests where they touch the two findings
  rather than the whole diff.
- **Not done here that a builder on the lead's computer does:** the rounds commands
  (claim, next, check, merge-target, finish, switch); runs on mini-2 (Windows), mac-1
  (macOS), mini-1 and mac1-vm; Firefox and WebKit browser runs; a render set; the commit
  skill and `moxi repo rules` (Commit-Check line); the moxi remote run.
- **Installed or worked around:** uv's `native-tls` in `/etc/uv/uv.toml`, the user
  `checker`, uv and the CA bundle copied for it, `tini` from apt (together about 1
  minute); Playwright's chromium 1248 and headless shell 1248 symlinked to the
  preinstalled 1243 under `/home/checker/.cache/ms-playwright` (under a minute); a venv
  of launcher alone without extras for L20's proof (about 2 minutes); the plain suite and
  the browser parts run detached with logs, as a foreground command ends at 10 minutes.
- **Times (UTC):** first command 20:53:46; the fix pushed 21:04:40; last push: the report
  commit, at 22:12. Test and check runs took about 70 of the 80 minutes of wall time
  (plain suite 17.5 min, static check 4.5 min, browser parts 43 min, the rest short).
- **Tokens** (this session's transcript, summed once per message id, taken at 22:12 UTC):
  input 156, cache read 8,959,452, cache creation 113,060, output 34,105; 82 requests.

## Hand-in

state: done
left: none
owed: Windows run on mini-2 of the changed test files: `moxi remote run mini-2 -- uv run --locked python -m pytest -n 2 packages/launcher/tests/test_page_child_preset.py packages/launcher/tests/test_cli.py`
owed: macOS run on mac-1 of the changed test files: `moxi remote run mac-1 -- uv run --locked python -m pytest -n 2 packages/launcher/tests/test_page_child_preset.py packages/launcher/tests/test_cli.py`
owed: launcher's browser tests in Firefox and WebKit: `uv run --locked python -m pytest -n 2 -m browser packages/launcher --ui-browser firefox`, and the same with `--ui-browser webkit` (each in parts of at most 140 tests)
owed: the render step at the tip: `moxi rounds render moxi/launch-helper B4`
owed: the scoped cloud check: `moxi rounds check moxi/launch-helper B4 --wait`
owed: `moxi-dev check --static` without this cloud report in the tree (its tags step fails only on `CLOUD-REPORT.md`)

Both findings are fixed in `03a955c67`, tests only; nothing under `packages/launcher/src`
changed. The whole plain suite (15225 passed, 14 skipped) and all 607 Chromium browser
tests passed here, and names, ruff and lint pass. No question for the operator.
