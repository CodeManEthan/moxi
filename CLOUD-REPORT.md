effort: high

# Small fixes: the list, group builds, the refusal and `--broken`, the pass

Start commit: `d05cf9a394e7a947038ee76564112c51f2439f61`, branch
`claude/cloud-gf-b1-grouped-fixes`. None of this was in the start commit
(`src/moxi_rounds/fixes.py` is the lead's mark of a review finding fixed and was left
alone; every new name is `small_fixes`/`fix.*`/`fix` sub-verbs).

Condition held: `events.VERSION` stays 1, no envelope change, no field of an existing type
changes meaning, `round.opened` keeps its required fields; no interface number, no
`index.STEPS` step. `index.DERIVED` goes 39 to 40 (a count of what a cached row is made
from, not the schema). The start commit's code reads logs holding every new event and
field (script and output below).

## What was built, file by file (packages/rounds)

- `src/moxi_rounds/small_fixes.py` (new, about 1,300 lines; kept as one module, see
  decisions): constants (setting, keys, event types, states, flow `fix`, note
  `small-fixes.md`, slug stem `fixes`); `Fix`, `Claim`, `Listing`, `Group`, `Plan`, `Made`,
  `Making`; `read`/`fold` (the list from the project log, fixed/back read from each
  group's round log); `file_of` (path shapes); `add`, `take_off`, `send_back` (gated
  `write.record` calls on the project log); `open_changes` (open builds of the project,
  `open_builds.read` plus `Git.changed_paths` from merge base to head, one read per build);
  `plan` (holds and the cut); `make`/`_claim`/`_finish` (claim under the project's lock,
  then `opening.open_round`, the note, `commissioning.commission` with
  `caller_=acts.NO_SESSION`); `opening_unmet`, `opened_fields`, `commission_unmet`,
  `check_broken`, `broken_of`, `broken_items`, `broken_line`; `tell`, `tell_broken`,
  `pass_due`; text and JSON of the list and the plan.
- `events.py`: four optional `round.opened` fields (`small_fixes`, `fix_group`, `broken`,
  `proof`); types `fix.added`, `fix.back`, `fix.grouped`, `fix.off`, after `hold.marked`.
- `state.py`: the four types handled by `_kept`; `State` gains no field.
- `board.py`: type words and `EVENT_STEPS` rows (no step) for the four types.
- `opening.py`: `open_round(..., group=None, broken=None, proof=None, comms=...)`; gate
  `small_fixes_held`; the new fields added to `round.opened`; the lead told after a
  `--broken` opening (`Opened.untold` says why nobody was told).
- `commissioning.py`: gate `not_a_small_fix` (calls `small_fixes.commission_unmet`).
- `index.py`: kind `broken` in `ITEMS`; `DERIVED` 40.
- `listing.py`: `Round.broken`, in the JSON row and as `broken: data, proof PTR` in the line.
- `showing.py`: `broken` in the head (JSON) and a `broken:` line after the checklist.
- `notice_timer.py`: `_group_small_fixes`, called in `_scan` right after `_start_ready`
  and before the `notices.tell_stalls` test, in its own try/except.
- `settings.py`: five round keys in `ROUND_KEYS`; counts checked (whole, at least 1 for
  files/most/least, at least 0 for days); least above most refused, read as each project
  sees the two.
- `settings.toml`: `defaults.small_fixes` (enum `any`/`grouped`), `small_fixes_days` (7),
  `small_fixes_files` (15), `small_fixes_least` (3), `small_fixes_most` (10), each with
  `doc`, `read`, `label`, `line`; the doc of `notices.timer` names the pass.
- `cli.py`: verb `fix` with sub-verbs `add`, `list`, `group`, `back`, `off`
  (`add_subparsers`; `fix` alone prints usage and exits 2; each writing one takes `--as`);
  `open --broken/--proof` with the help that it never speaks for what may break later;
  `commission` prints `small fixes: <path>` when the round has the note; docstring verbs.
- `README.md`: the `open` row, five `fix` rows in Commands, a part "Small fixes" after
  "Flows and steps", five rows in Config. `CHANGELOG.md`: one bullet first under
  "## Unreleased".
- Tests: `tests/test_small_fixes.py` (new, 84 items); pinned sets in `test_events.py`,
  `test_settings.py`, `test_project_settings.py`, `test_show.py`, `test_list.py`,
  `test_api.py` (round data gains `broken`), `test_references.py` (`DERIVED == 40`);
  `test_index.py` gains a row-made-before test.
- Outside the package: `packages/moxi-dev/renames.tsv`, 30 `keep` rows (the static
  check's renames step flags the event/JSON key `round`, the metavar `NAME`, the
  `projects set` verb in tests and `open_builds`' own `.round` attribute; each row covers
  one exact line of my files, as packages/moxi-dev/README.md says).

## Readings A to U

- A (major): as read. Four types in the project log, handler `_kept`; fixed and
  back-after-drop are read from the group's round log (finish.done via
  `questions.finished_stages`; dropped/closed state), so they hold when an older Moxi
  lands or drops the round. `added_at` is kept through every return.
- B (minor): as read. Name as a slug (`folders.is_slug` shape); a name in any of the four
  states is refused and the entry line shown; `--package` once or twice, two different;
  `--file` relative, `\` read as `/`, `./` dropped, absolute, drive, `..`, an empty path or
  step refused as usage (exit 2); TEXT may be multi-line; `--see` by `pointers.unmet`;
  `--after` by `needs.is_need`.
- C (minor): as read. `off` of a grouped fix is refused naming `fix back`; `back` after the
  group's build finished is refused.
- D (major): as read. A build with `repo` equal to the project, in any project's round;
  whole-path, case-kept match; no head yet holds nothing; an unreadable one is named on a
  line of its own; an `--after` that reads `GONE` holds for good, naming `fix off`.
- E (major): as read. Found and followed: the second package of a one-package group is
  that of the oldest free fix naming it and another; a fix that would go over a cap is
  passed over and the next tried; a fix with more files than a group holds stays waiting
  with why; a group not due names what it waits for.
- F (minor): as read. One planning function (`plan`) for `fix group` and the pass; a group
  is open from its claim until its build is finished or its round has ended.
- G (minor): as read. Days 0 makes a group at once. Least above most refused by the
  config check (`moxi config` / any load), per project.
- H (major): as read, plus one addition: a per-project making lock (a thread lock and a
  file lock, `small-fixes/<project>.lock` under Moxi's locks folder) so a second run does not
  finish the same not-whole claim at the same time as the first; the pass tries it once and
  skips the project when it is held, by hand waits up to 120 s. The claim gate under the
  project's lock still guards on its own (tested with the making lock bypassed). Git
  (`heads`, changed paths) is read before the project's lock is taken.
- I (minor): as read. Slug and branch `fixes-<package>-<n>`, package lower-cased, other
  characters `-`, cut to 40; lowest n free of rounds, earlier claims and repo branches;
  repo is the project; round lead left out; builder the project's lead, else `--as` by
  hand; the pass skips a project with no lead and `fix group` says why.
- J (minor): as read. A `fix` flow replaced by one with a design step or no build is
  refused before the claim.
- K (minor): as read. A group in a project with a checklist opens with an empty checklist;
  the note says so and how a fix an item applies to leaves the group.
- L (minor): found that neither `commission`'s print nor `moxi rounds brief` names
  `small-fixes.md` (the brief names the round's folder and description; the description
  names the note). Smallest way, done: `moxi rounds commission` prints
  `small fixes: <path>` when the note is there (one line in cli.py, a file already
  changed). The brief itself is not changed (briefing.py is not mine).
- M (major): as read. Gate of `open_round`; group status is the `group=` argument, never a
  flag; checklist step-ups are judged with `stepping.judge_from` and not refused.
- N (major): as read. `round.opened` records `small_fixes: "grouped"`; a commission is
  refused only when the setting is `grouped` now, the opening recorded it, the flow
  followed now has no design step and the opening has no `broken` and no `fix_group`; a
  group's one stage may be commissioned (again after a drop), a second stage is refused.
- O (minor): as read; the project is filled in.
- P (minor): as read. One without the other, an unknown reason and a proof of no pointer
  shape are usage errors (exit 2); with a design flow refused (exit 3); taken whatever the
  setting says.
- Q (minor): as read. Key `("broken", <round>)` for a `--broken` opening and
  `("small-fixes", <round>)` for a pass's group; a refusal in the pass is told once per
  reason code; `fix group --open` by hand tells nobody.
- R (minor): as read. Kind `broken` in `index.ITEMS`, `DERIVED` + 1; a row made before is
  stale and read again from the log (test in test_index.py).
- S (minor): as read. The pass skips a project on hold and one whose log can't be read; the
  claim's gate reads `on_hold.of_project` again in the pass only.
- T (minor): as read. `--json` prints `{"project", "computed", "fixes": [...]}` with every
  fix of all four states; no `fix group --json`.
- U (minor): as read.

## Other decisions

- `fix off` (minor): the repo's names check refuses the CLI verb `off` (MX4). The design
  names the sub-verb, so it carries `# noqa: MX4 -- the list's own word: a fix taken off
  it`. Renaming it to `remove` would be a one-line change if the lead prefers.
- One module (minor): small_fixes.py is about 1,300 lines; the brief allows a second
  module past about 600. The parts are tightly bound (the plan, the claim and the finish
  share the fold), so it stays one; splitting the text/JSON half off is mechanical.
- The group's commissioning on a refused run (minor): the claim stands and the next run
  finishes it; with the pass the lead is told once per reason code. Forecloses nothing.
- Making lock (minor, see H): forecloses nothing; the pass never blocks on it.

## Design misfits found

- None that needed another file. `api.round_data`'s docstring lists head keys but not
  every one (`checklist` is missing already); `broken` is not added there because api.py
  is not mine; the README says where it is in the JSON.

## New events: fields and whole examples (from the scratch run)

- `fix.added`: `name`, `packages`, `files`, `text` (required), `see`, `after`.
  `{"v": 1, "n": 3, "at": "2026-12-22T08:22:26Z", "actor": "scout", "type": "fix.added", "name": "dial-label", "packages": ["widgets", "gauges"], "files": ["src/gauges/dial.py", "src/widgets/count.py"], "text": "The dial's label says count where it means total.", "see": "comms:101"}`
- `fix.grouped`: `round`, `packages`, `branch`, `names` (all required).
  `{"v": 1, "n": 5, "at": "2026-12-22T08:22:28Z", "actor": "scout", "type": "fix.grouped", "round": "acme/fixes-widgets-1", "packages": ["widgets", "gauges"], "branch": "fixes-widgets-1", "names": ["count-off-by-one", "dial-label", "rows-blank-line"]}`
- `fix.back`: `name`, `reason` (required), `round`.
  `{"v":1,"n":6,"at":"2026-12-22T08:22:43Z","actor":"lead-acme","type":"fix.back","name":"rows-blank-line","round":"acme/fixes-widgets-1","reason":"The build left it out: the blank line comes from the gauges table."}`
- `fix.off`: `name`, `reason` (both required).
  `{"v":1,"n":7,"at":"2026-12-22T08:22:43Z","actor":"lead-acme","type":"fix.off","name":"readme-typo","reason":"Fixed by hand in the docs round."}`
- `round.opened`, new optional fields: `small_fixes` (`"grouped"` when it was), `fix_group`
  (the names), `broken`, `proof`:
  `{"v":1,"n":1,"at":"2026-12-22T08:22:28Z","actor":"scout","type":"round.opened","description":"3 small fixes of widgets and gauges, grouped: each fix's text is in small-fixes.md in this round's folder","flow":"fix","steps":[{"step":"build","by":"builder","model":"second"},{"step":"verify-build","by":"checker","model":"third"},{"step":"finish","by":"builder"}],"ruling_search":true,"small_fixes":"grouped","fix_group":["count-off-by-one","dial-label","rows-blank-line"]}`
  `{"v":1,"n":1,"at":"2026-12-22T08:22:29Z","actor":"lead-acme","type":"round.opened","description":"stop losing rows","flow":"fix","steps":[{"step":"build","by":"builder","model":"second"},{"step":"verify-build","by":"checker","model":"third"},{"step":"finish","by":"builder"}],"ruling_search":true,"small_fixes":"grouped","broken":"data","proof":"comms:202"}`

## The real command once (scratch home: HOME, MOXI_HOME and every XDG dir in a fresh temporary folder; made-up project `acme`, config `[projects.acme] small_fixes = "grouped"`)

```
$ moxi rounds fix add acme count-off-by-one --package widgets --file src/widgets/count.py --text The row count is one too many. --as scout
added: count-off-by-one   widgets   waiting   0 min   src/widgets/count.py
[exit 0]

$ moxi rounds fix add acme rows-blank-line --package widgets --file src\widgets\rows.py --text A blank line is printed after the last row. --as scout
added: rows-blank-line   widgets   waiting   0 min   src/widgets/rows.py
[exit 0]

$ moxi rounds fix add acme dial-label --package widgets --package gauges --file src/gauges/dial.py --file src/widgets/count.py --text The dial's label says count where it means total. --see comms:101 --as scout
added: dial-label   widgets, gauges   waiting   0 min   src/gauges/dial.py, src/widgets/count.py
[exit 0]

$ moxi rounds fix add acme readme-typo --package docs --file README.md --text A word is spelt twice. --as scout
added: readme-typo   docs   waiting   0 min   README.md
[exit 0]

$ moxi rounds fix add acme count-off-by-one --package widgets --file src/widgets/other.py --text Again. --as scout
moxi rounds fix: refused, with nothing written:
  - count-off-by-one is on the list of acme already, and a name is used once: count-off-by-one   widgets   waiting   0 min   src/widgets/count.py
    run: give the fix another name: moxi rounds fix add acme NAME --package P --file PATH --text TEXT
[exit 3]

$ moxi rounds fix list acme
docs:
  readme-typo   docs   waiting   0 min   README.md
widgets:
  count-off-by-one   widgets   waiting   0 min   src/widgets/count.py
  dial-label   widgets, gauges   waiting   0 min   src/gauges/dial.py, src/widgets/count.py
  rows-blank-line   widgets   waiting   0 min   src/widgets/rows.py
fixed: 0   taken off: 0
[exit 0]

$ moxi rounds fix group acme
group of widgets and gauges: 3 fixes, 3 files, due: 3 fixes, at least 3
  would open acme/fixes-widgets-1 on the branch fixes-widgets-1
  count-off-by-one   widgets   waiting   0 min   src/widgets/count.py
  dial-label   widgets, gauges   waiting   0 min   src/gauges/dial.py, src/widgets/count.py
  rows-blank-line   widgets   waiting   0 min   src/widgets/rows.py
group of docs: 1 fix, 1 file, not due: 1 of the 3 fixes it is made with, or its oldest's 7 days of waiting; it has waited 0 min
  readme-typo   docs   waiting   0 min   README.md
[exit 0]

$ moxi rounds fix group acme --open --as scout
grouped count-off-by-one, dial-label, rows-blank-line of widgets and gauges into acme/fixes-widgets-1
opened acme/fixes-widgets-1   flow fix
note: /tmp/sf-demo2.sMYSgc/home/notes/acme/rounds/fixes-widgets-1/small-fixes.md
commissioned B1 of acme/fixes-widgets-1: branch fixes-widgets-1, builder lead-acme, worktree /tmp/sf-demo2.sMYSgc/moxi/data/rounds/worktrees/acme/fixes-widgets-1
left waiting:
  readme-typo: its group waits: 1 of the 3 fixes it is made with, or its oldest's 7 days of waiting; it has waited 0 min
[exit 0]

$ moxi rounds fix list acme
docs:
  readme-typo   docs   waiting   0 min   README.md
in a group:
  count-off-by-one   widgets   in a group acme/fixes-widgets-1   0 min   src/widgets/count.py
  rows-blank-line   widgets   in a group acme/fixes-widgets-1   0 min   src/widgets/rows.py
  dial-label   widgets, gauges   in a group acme/fixes-widgets-1   0 min   src/gauges/dial.py, src/widgets/count.py
fixed: 0   taken off: 0
[exit 0]

$ moxi rounds open acme/quick-patch --description patch the widget --flow fix --as lead-acme
moxi rounds open: refused, with nothing written:
  - acme keeps small fixes on its list (small_fixes = "grouped"), and a round whose flow has no design step is opened only by a group; put the fix on the list, where a group build takes it: moxi rounds fix add acme NAME --package P --file PATH --text TEXT; or, for a fix to something broken now, open it with --broken use|data|landings --proof PTR (broken in use, losing messages or data, or stopping other builds from landing)
    run: moxi rounds fix add acme NAME --package P --file PATH --text TEXT, then moxi rounds fix group acme --open
[exit 3]

$ moxi rounds open acme/hot-patch --description stop losing rows --flow fix --broken data --proof comms:202 --as lead-acme
opened acme/hot-patch   flow fix (build, verify-build, finish)
folder: /tmp/sf-demo2.sMYSgc/home/notes/acme/rounds/hot-patch
broken: data, proof comms:202
the project's lead was told
[exit 0]

$ moxi rounds show acme/hot-patch
[first line left out here, since the public scan reads it as a pointer: the word for a
 round, then acme/hot-patch   open   flow fix (build, verify-build, finish)]
description: stop losing rows
lead: lead-acme (the project's; moxi rounds mark acme/hot-patch --lead NAME records the round's own)
folder: /tmp/sf-demo2.sMYSgc/home/notes/acme/rounds/hot-patch
step: commission, ready
close waits for: step commission, ready; step build, not-due; step check, not-due; step render, not-due; step verify-build, not-due; step finish, not-due; a finished stage: the plan holds none
broken: data, proof comms:202

builds: 0

waiting items: none

switches: none

decisions: none

questions: none

rulings: none

verdicts: none

repairs: none

history: 1 event
  1  2026-12-22 08:22:29  lead-acme  round.opened
[exit 0]

$ moxi rounds list acme
acme/fixes-widgets-1   open   flow fix   step build of B1, ready   open questions: 0   parked: 0
acme/hot-patch   open   flow fix   step commission, ready   broken: data, proof comms:202   open questions: 0   parked: 0
[exit 0]

$ moxi rounds fix --help
usage: moxi rounds fix [-h] FORM ...

Keep a project's small fixes on a list and make group builds of them: faults
too small for a round of their own, each with a name, its package, the files
it is expected to change and what is wrong. A group is one round in the flow
fix with one build that makes several of them.

positional arguments:
  FORM
    add       Put a small fix on the project's list. A name used once, in any
              state, is never used again.
    list      Show the project's small fixes: the waiting ones by package,
              oldest first, each with its age, files and what holds it, then
              those in a group, then the number fixed and taken off.
    group     Print the groups the project's list would make, and each waiting
              fix left out with why; with --open, make them: one round each in
              the flow fix, its note of the fixes and its one stage
              commissioned. A group cut off part-way by an earlier run is
              finished first.
    back      Send a fix of a group back to wait, before the group's build has
              finished: one the builder left out. It may go into a later
              group.
    off       Take a waiting fix off the project's list, with the reason.

options:
  -h, --help  show this help message and exit
[exit 0]
```

"the project's lead was told": the comms module is installed in this workspace, so the
teller ran against the scratch home's own comms store (no real comms was reached).

Then `fix back` and `fix off` in the same home:

```
$ moxi rounds fix back acme rows-blank-line --reason The build left it out: the blank line comes from the gauges table. --as lead-acme
sent back: rows-blank-line   widgets   waiting   0 min   src/widgets/rows.py
[exit 0]

$ moxi rounds fix off acme readme-typo --reason Fixed by hand in the docs round. --as lead-acme
taken off: readme-typo   docs   taken off   0 min   README.md
[exit 0]
```

### One whole `fix list --json` (after `fix group --open`, before back and off)

```json
{
  "project": "acme",
  "computed": "2026-12-22T08:22:30Z",
  "fixes": [
    {"name": "count-off-by-one", "packages": ["widgets"], "files": ["src/widgets/count.py"],
     "text": "The row count is one too many.", "see": null, "after": null,
     "state": "grouped", "round": "acme/fixes-widgets-1", "reason": null,
     "added_at": "2026-12-22T08:22:25Z", "added_by": "scout", "age_s": 5, "held": null},
    {"name": "rows-blank-line", "packages": ["widgets"], "files": ["src/widgets/rows.py"],
     "text": "A blank line is printed after the last row.", "see": null, "after": null,
     "state": "grouped", "round": "acme/fixes-widgets-1", "reason": null,
     "added_at": "2026-12-22T08:22:26Z", "added_by": "scout", "age_s": 4, "held": null},
    {"name": "dial-label", "packages": ["widgets", "gauges"],
     "files": ["src/gauges/dial.py", "src/widgets/count.py"],
     "text": "The dial's label says count where it means total.", "see": "comms:101",
     "after": null, "state": "grouped", "round": "acme/fixes-widgets-1", "reason": null,
     "added_at": "2026-12-22T08:22:26Z", "added_by": "scout", "age_s": 4, "held": null},
    {"name": "readme-typo", "packages": ["docs"], "files": ["README.md"],
     "text": "A word is spelt twice.", "see": null, "after": null, "state": "waiting",
     "round": null, "reason": null, "added_at": "2026-12-22T08:22:26Z",
     "added_by": "scout", "age_s": 4, "held": null}
  ]
}
```

(The command prints it indented one key per line; the content is as above.)

## Older logs read by the start commit's code (script, not a test)

A script in a fresh temporary folder: new code writes a project log with all four new
types and two `round.opened` with every new field (one group, one `--broken`); copies go
into a second scratch home; `git worktree add --detach <tmp>/start d05cf9a…`, and with
`PYTHONPATH=<tmp>/start/packages/rounds/src` (checked: `moxi_rounds` loads from there)
it runs `log.read` (8 events), `state.fold` (8 in the history), folds both rounds,
`moxi rounds list acme`, `show` of both rounds, `next acme/fixes-widgets-1`,
`commission acme/fixes-widgets-1 --repo acme --branch fixes-widgets-1 --builder lead-acme`
(made B1 with its worktree) and `list acme --json`: every exit 0. The worktree was then
removed by its full name (`git worktree list` shows only the main checkout). Its core:

```sh
git -C <repo> worktree add -q --detach "$BASE/start" d05cf9a394e7a947038ee76564112c51f2439f61
export PYTHONPATH="$BASE/start/packages/rounds/src"
uv run --locked --project <repo> python - "$HOME/notes/acme/rounds" <<'PY'
import sys
from pathlib import Path
from moxi_rounds import log, state, cli
rounds = Path(sys.argv[1])
events = log.read(log.project_log(rounds))
print(len(events), len(state.fold(events).history))
for slug in ("fixes-widgets-1", "hot-patch"):
    st = state.fold(log.read(log.round_log(rounds / slug)))
    print(slug, st.status, st.flow)
for argv in (["list", "acme"], ["show", "acme/hot-patch"], ["show", "acme/fixes-widgets-1"],
             ["next", "acme/fixes-widgets-1"],
             ["commission", "acme/fixes-widgets-1", "--repo", "acme", "--branch",
              "fixes-widgets-1", "--builder", "lead-acme", "--as", "lead-acme"],
             ["list", "acme", "--json"]):
    print(argv, cli.main(argv))
PY
git -C <repo> worktree remove --force "$BASE/start"
```

## Tests added, beside the line each proves (tests/test_small_fixes.py unless named)

- add, list, off: `test_add_writes_one_event_and_the_list_shows_the_waiting_by_package_oldest_first`
  (event, text and `--json`), `test_off_takes_a_waiting_fix_off_with_its_reason_and_the_count_says_so`;
  a name twice for each of the four states:
  `test_a_name_used_once_is_refused_again_and_the_refusal_shows_the_entry[waiting|grouped|fixed|off]`;
  shapes of B: `test_a_file_is_kept_relative_to_the_root_with_slashes` (Windows path,
  `./`, case kept), `test_a_shape_that_cannot_be_used_is_refused_as_usage_with_nothing_written`
  (`..`, absolute, drive, empty, an empty step, a bad name, the same package twice,
  three packages, blank text, an `--after` of no build, no package),
  `test_see_and_after_are_kept_and_a_see_of_no_known_shape_is_refused`;
  `off` in a group: `test_off_for_a_fix_in_a_group_is_refused_and_names_fix_back`;
  `fix` alone: `test_fix_alone_prints_its_usage_and_exits_2`.
- groups: `test_groups_are_cut_by_package`, `test_a_fix_that_spans_two_packages_brings_them_into_one_group`,
  `test_the_files_cap_counts_a_shared_file_once_and_passes_over_one_too_many`,
  `test_a_fix_with_more_files_than_a_group_holds_stays_waiting_named_with_why`,
  `test_the_fixes_cap_takes_ten_and_leaves_the_rest_waiting`,
  `test_fewer_than_three_wait_until_the_oldest_has_waited_seven_days` (not a second
  before), `test_each_setting_is_read_from_the_projects_table[…]` (all five),
  `test_a_least_above_the_most_is_refused_by_the_config_check`.
- holds: `test_a_fix_after_a_build_waits_until_it_finishes`,
  `test_a_fix_after_a_build_that_can_never_finish_is_held_for_good`,
  `test_a_fix_whose_file_an_open_build_changes_waits_and_names_the_build` (a real branch in
  a made-up repo), `test_an_open_build_with_no_commit_holds_nothing`,
  `test_an_open_build_that_cannot_be_read_is_named_on_a_line_of_its_own`.
- `test_fix_group_without_open_prints_the_groups_and_writes_nothing` (no event, folder,
  branch or worktree).
- `--open`: `test_open_makes_the_round_its_note_and_its_commission_once`,
  `test_open_in_a_project_with_a_checklist_marks_none_and_the_note_says_so`,
  `test_a_fix_flow_with_a_design_step_is_refused_before_the_claim`.
- outcomes: `test_a_landed_group_makes_its_fixes_fixed_but_not_one_sent_back` (and `back`
  after the finish refused), `test_a_dropped_round_sends_every_fix_back_with_its_first_date_to_be_grouped_again`.
- cut-offs and refused commissions:
  `test_a_run_cut_off_is_finished_by_the_next_with_one_round_and_one_build[opening-open_round|small_fixes-note|commissioning-commission]`,
  `test_a_branch_in_the_way_refuses_the_commission_and_a_later_run_finishes_it`,
  `test_a_target_that_cannot_be_read_refuses_and_is_finished_later`.
- refusal: `test_with_grouped_an_opening_in_a_fix_only_flow_is_refused_with_the_add_command`,
  `test_with_grouped_a_flow_of_your_own_with_no_design_is_refused_and_one_with_is_not`,
  `test_with_grouped_a_round_its_checklist_marks_step_up_is_not_refused`,
  `test_with_grouped_a_round_moved_to_a_fix_only_flow_is_refused_at_its_commission`,
  `test_with_grouped_a_groups_second_stage_is_refused_and_its_one_stage_taken_again`,
  `test_with_any_or_no_setting_open_and_commission_write_what_they_write_without_it`
  (byte for byte), `test_rounds_opened_before_the_setting_and_by_an_older_moxi_are_commissioned`,
  `test_the_setting_turned_off_again_refuses_nothing`.
- `--broken`: `test_broken_with_a_proof_opens_records_shows_lists_and_commissions[use|data|landings]`
  (also: lead told once with reason and proof),
  `test_broken_without_a_proof_or_with_a_wrong_one_is_refused[…]` (no proof, proof alone,
  unknown reason, proof of no shape, design flow),
  `test_the_help_says_broken_never_speaks_for_what_may_break_later`,
  `test_a_broken_opening_nobody_is_told_of_stands_and_says_so[no comms|no lead|raises]`.
- the pass (through `notice_timer.scan` with stand-ins):
  `test_the_pass_makes_a_due_group_once_and_tells_the_lead_once`,
  `test_the_pass_waits_for_an_open_group_of_the_package_and_makes_one_after_it_landed`,
  `test_the_pass_makes_no_group_where_it_should_not_and_the_others_still[any|on hold|no lead|unreadable]`,
  `test_a_package_of_another_project_is_untouched`,
  `test_a_failure_in_the_pass_stops_neither_the_self_start_nor_the_stalls`,
  `test_the_pass_works_with_tell_stalls_false`,
  `test_a_refusal_in_the_pass_is_told_once_and_the_group_finished_later`.
- two at once: `test_two_passes_at_once_make_one_group_one_round_one_build_and_one_tell[held|bypassed]`
  (two threads; `held`: the making lock is held by the first, `bypassed`: both meet at the
  claim behind a barrier).
- older logs: `test_logs_with_no_new_event_or_field_fold_and_list_as_before`.
- pinned sets: test_events.py (four types), test_settings.py and
  test_project_settings.py (five keys, defaults, units), test_show.py/test_list.py/
  test_api.py (`broken` key), test_references.py (`DERIVED` 40); test_index.py
  `test_a_row_made_before_what_is_broken_was_kept_reads_it_from_the_log` (a row made
  before reads as stale and is read again).

## Suites run (as an ordinary user, umask 022, `UV_PYTHON=3.12`, every run under `timeout`)

- tests/test_small_fixes.py, five times under `-n 2`: 84 passed each time (11.1 s,
  11.2 s, 10.9 s, 11.5 s, 11.5 s).
- Timing test `test_two_passes_at_once…` (both params), five times under `-n 2`: 2 passed
  each time (1.87 s, 1.06 s, 1.80 s, 1.39 s, 1.60 s).
- Whole packages/rounds suite once (`-n 4`): 8683 passed, 70 failed, 5 skipped, 604 s.
  - 68 failures in tests/test_rule.py: this sandbox's interpreter (Python 3.12.3) argparse
    refuses a positional after options when an earlier positional is optional
    (`unrecognized arguments: Q1`). The same 68 fail at the start commit here (run in a
    temporary worktree of d05cf9a, removed by its full name): not this change.
  - 2 failures were pins of sets this change adds to (test_api.py round data gains
    `broken`; test_references.py `DERIVED == 39`): updated; then test_api.py,
    test_references.py, test_list.py, test_show.py and test_index.py: 220 passed.
- Browser tests (`pytest -m browser`, `-n 4`, `PLAYWRIGHT_BROWSERS_PATH` a folder of
  symlinks named for build 1248 pointing at the installed 1243): 141 passed, 194 s.
- `uv run --locked moxi-dev check --static`: tags, refs, names, ruff, renames, release,
  pronouns, machine, times and reads pass (lock, stamps, web not run by `--static`).
- `uv run --locked moxi-dev check --only lint`: rounds' import contracts 3 kept, 0 broken,
  deptry clean; the one failure is the known `_wmi` finding in
  packages/moxi-dev/tests/test_kit.py.

## The scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from
d05cf9a394e7a947038ee76564112c51f2439f61 .` after both commits. Its first run found one
hit, in this report only: the first line of `show`'s output above read as a round
pointer; that line is now described instead. The run on the final commits exits 0 with no hit.
My own read of `git diff d05cf9a..HEAD`: no home path, machine name, user name, token or
key (paths in this report are of the temporary scratch home).

## To turn it on (deploy steps for the lead; nothing turned on here)

1. Update every machine that reads the config file to a Moxi with this change first. An
   older Moxi's config check refuses a key it doesn't know in a project table
   (`settings._check_project`: "is not a key of a project table"), so a config file with
   `small_fixes` stops an older Moxi's `moxi rounds` commands until that machine is
   updated. (Read in the start commit's code for a project table; what it makes of a
   new key under `[defaults]` was not run here, so put the keys in project tables, or
   check that first.)
2. Set `[projects.<key>] small_fixes = "grouped"` (or `[defaults]` for all). Optionally
   `small_fixes_files`, `_most`, `_least`, `_days`.
3. The project needs a lead (`moxi rounds projects set <key> --lead NAME`) for the pass to
   make groups and for `--broken` tells; `notices.timer` on for the pass to run.
4. No store migration: the index re-derives rows made before (`DERIVED` 40).
5. Leaving the setting at `any` (shipped) changes nothing: the list and `fix group` still
   work by hand.

## What the lead must know before the local checks

- Owed on Windows and macOS (not run here): tests/test_small_fixes.py, test_events.py,
  test_settings.py, test_project_settings.py, test_show.py, test_list.py, test_index.py,
  test_api.py, test_references.py. The tests use no path separators, line endings or file
  modes of one system (an unreadable build is made by renaming its `.git`; a Windows path
  is given as text).
- `renames.tsv` gains 30 `keep` rows for lines of these files.
- `fix off` carries a `noqa: MX4` mark.
- test_rule.py fails here only because of this sandbox's Python 3.12.3 argparse.
- The demo's `--broken` tell went to a scratch comms store inside the temporary home.
