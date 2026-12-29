# B12 build: start-lines-count (cloud builder)

Branch `claude/cloud-build-slp-b12`, from base `0495bbb9de36e5404db827014c92781629dfd2f2`.
One package touched: `packages/turns`. All four slices are built and pushed.

| Slice | Commit | Subject |
|---|---|---|
| S1 | `465d13f1` | turns: list every entry a start asks in start_plan |
| S2 | `0169dc2e` | turns: give the start count the room in the start's own steps |
| S3 | `581c9874` | turns: the doctor warns only for a start row asked while listed |
| S4 | `4e500cfd` | turns: describe the plan, the count and the doctor as they are |
| fix | `cd436672` | turns: word the doctor's listed-only warning without a possessive |

The fix commit rewords one sentence of S3 that read "turns's start row" (pushed commits
are not amended here).

**turns' interface is 21.** The base's highest is 20. I could not see the lead's main
(GitHub's main is old), so if main's highest is no longer 20 at hand-in, take the next
free number in `module.py`, the README, the changelog, `tests/test_doctor.py` and
`tests/test_start_plan_asked.py`.

**Read this first: six tests of five other packages fail at this tip.** Each pins the
behaviour the brief has this build change. They are listed under "Other packages' tests"
below and under `owed:`. I changed nothing outside turns.

## S1: `start_plan` lists every entry a start asks

- New in `listeners.py`: `asked(registry, the_plan)` gives everything a start asks, as
  `Asked(name, kind, listed)`, and what is skipped. First the list's entries in order,
  then by name the modules off the list whose rows are asked and the packages that only
  announce a constant line. `start_plan`, the start count and the doctor all read it, so
  the three name the same things. `plan()` itself is untouched.
- `StartEntry` gains `is_unlisted` (false by default). A package that only announces a
  line is an entry of kind `line` (`LINE_KIND`); one that the list names stands at its
  place in the list and is not marked unlisted.
- The listed entries' numbers are exactly as before whenever no unlisted entry has kept
  text (the same code path, moved into `_nominal_shares`).
- An unlisted entry's share is what the listed entries' nominal shares leave: 0 where the
  list has an entry that shares. On a list that names no package the unlisted listener
  entries split the total as listed ones would. A line entry has the room left after
  every listener entry's nominal share. The docstring says the start count gives the
  real number.
- Under `skipped`, with constants exported from turns' API: `SKIPPED_LEFT_OUT`
  ("named in start.left_out") for a name the setting holds, read from the config `env`
  places, and `SKIPPED_LISTED_ONLY` ("its start row is asked only while it is on
  start.order") for a module off the list whose start rows all carry `listed_only`. The
  old reason "registers a start row but is not on start.order" is gone.
- The stamp is still not read; `off` still comes from the caller.
- Interface 21 in `module.py`, with the pin in
  `tests/test_doctor.py::test_the_announcement_declares_the_doctor_budget_and_store`.
- Tests: new `tests/test_start_plan_asked.py` (14). Changed where they pinned the old
  words: `test_listeners.py` (two tests), `test_start_text_off.py` (two tests), and
  `test_start_block.py`, whose check that 20 is the newest interface became a check that
  20 is offered (the newest is now asserted for 21).
- Checks before the commit: names pass, ruff pass; 560 passed, 1 skipped in the start,
  plan, doctor and contract files.
- For the next slice: `asked()` is the one list of what is asked.

## S2: the start count gives the room in the start's own steps

- **One sharing.** `_share_start` is split: `share_start_pieces(parts, total)` works the
  four steps out and logs nothing, returning a `StartShared`; `_share_start` joins its
  texts and logs what it said. The steps were moved, not rewritten, and B2's tests
  (`test_start_room.py`, `test_start_block.py`, `test_start_unlisted.py`,
  `test_start_left_out.py`, `test_start_sizes.py`) pass untouched: 216 passed right after
  the split.
- The count builds the same `StartSaid` parts a start builds, from the previews, the
  recorded sizes and the announced lines, and shares through `share_start_pieces`. Its
  texts joined equal a real start's text for the same answers; the tests compare against
  a real start.
- A package off the list has a row like a listed one (`StartCostRow.is_unlisted`). A
  constant line is counted by turns from the announcement, as the block writes it
  (`- name: line`), with the package's facts under it.
- `StartCost.no_room` names each package of step 3 that gets no room at all or loses its
  line, also where the mark would not fit; `no_room_line_chars` is the mark's length when
  it is in the start (0 otherwise); `StartCostRow.has_no_room` marks the row.
- A name in `start.left_out` is off in every count (`is_off` on its row, as for a launch),
  and `StartCost.left_out` names those. `StartParts` gains `by_itself`, `lines` and
  `left_out`. Every new field has a default; `as_dict` gains the matching keys.
- `StartCost.unlisted` keeps its meaning for a reader, "has no row and is off for every
  agent", and now holds only the modules no start asks while off the list (fleet, turns'
  own line, and a module with a preview and no start row).
- Tests: new `tests/test_start_count_room.py` (25): a list that names no package, one
  like the shipped list and one with a line package in the middle, each on a start with
  room, exactly full, one character short, half the remaining room, and less room than
  the mark needs; left_out; off; reached; kept text of an unlisted package.
  `test_start_cost.py`: two helpers read the new shape, and the test of turns' own
  preview registers turns' row with `listed_only` as the real row has it.
- Checks before the commit: names pass, refs pass, ruff pass; 430 passed.

## S3: the doctor

- `moxi doctor turns` no longer warns for a package off the list.
- A `start list: NAME` warning stays for a module off the list whose start rows are all
  `listed_only`: "the start row of NAME is asked only while NAME is on start.order, and
  it is not, so it adds no start context". That is fleet's row and turns' own line.
- The `start list` row reads `asks A, B; besides the list, C, D; skipped ...`. A name in
  `start.left_out` that would be asked stands under skipped with its reason.
- Tests: `test_doctor.py`, the start-list test changed and two added (74 in the file).
- Seen on the real packages in a throwaway home (below): the shipped list warns for
  turns only, as before this build.

## S4: docs

README (the start count's section, `start_plan`'s paragraph, a paragraph on the doctor's
rows), the API text in `__init__.py`, the note on interface 21 in `module.py`, the module
texts of `listeners.py` and `startcost.py` (changed with each slice's code), and one
bullet at the top of the changelog's Unreleased section.

## The real packages, in a throwaway home

Linux, HOME, MOXI_HOME, the XDG folders and MOXI_ANCHOR_HOME all under
`/home/checker/scratch/probe/home`. No harness was started.

- Shipped list: entries launcher, comms, notes, directories, memory, machines, fleet with
  their shares (1358, then 1355 each), then `rounds listener 0 unlisted`; skipped
  `turns: its start row is asked only while it is on start.order`. The count:
  `unlisted ('turns',)`.
- `start.order = ["comms"]`, `start.left_out = ["memory"]`: entry comms 9500, then
  directories, launcher, machines, notes, rounds unlisted with 0; skipped memory (left
  out), fleet and turns (listed only). The count shows memory `off`, 0 of 272
  characters, `left_out ('memory',)`. The doctor: `asks comms; besides the list,
  directories, launcher, machines, memory, notes, rounds; skipped ...`, and warnings for
  fleet and turns only.

## Tests and checks at the end

- turns, whole suite at `4e500cfd`, `-n 2`, 731.39 s: **7908 passed, 44 skipped, none
  failed.**
- A first whole run at the same tip stopped advancing at about 90% with both workers
  idle. I interrupted it after 22 minutes: 7182 passed, 38 skipped, none failed. I could
  not get the name of the test it stood in. The second run, verbose and with a stack
  dump armed for any test over 4 minutes, ran through with no dump. So one hang, not
  reproduced; whether the base has it I did not try. This is why the suite ran twice.
- After `cd436672` (one sentence in `doctor.py` and its test): `test_doctor.py`, 73
  passed, 1 skipped; the whole suite was not run a third time.
- turns' browser tests in Chromium at `cd436672`, `-m browser -n 2`, 213.09 s: 86 passed.
- The new and changed files five times under `-n 2` (`test_start_plan_asked.py`,
  `test_start_count_room.py`, `test_start_cost.py`, `test_doctor.py`,
  `test_listeners.py`, `test_start_text_off.py`, `test_start_block.py`): 412 passed,
  1 skipped, each of the five times.
- `moxi-dev check --static` at `cd436672`: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times, reads, starts pass).
- `moxi-dev check --only lint packages/turns`: sync pass, lint pass, exit 0.
- No timed test failed on its bound here.

### Other packages' tests (the landing list, run once at `cd436672`)

All 44 files of `b12-landing-list.md`, one run per package, browser tests deselected:
comms 430 passed, 5 skipped, 1 failed; directories 22; fleet 21; launcher 1040 passed,
3 skipped, 1 failed; machines 50 passed, 2 failed; memory 129 passed, 1 failed; moxi-dev
79; notes 32; remote 2; rounds 187 passed, 1 failed; services 12; usage 401.

The six that fail, none of them red at the base by what they assert (each asserts the
value the base gives; I did not run them at the base):

| Test | What it pins | Whose |
|---|---|---|
| `packages/comms/tests/test_start_preview.py::test_comms_off_the_start_list_still_counts_on_codex_and_is_unlisted_on_claude` | `'comms' in cost.unlisted` with comms off the list | comms |
| `packages/launcher/tests/test_start_kept.py::test_a_text_the_launch_goes_without_leaves_its_room_to_the_kept_text` | `plan.entries` names equal `['launcher']`; the installed packages off that list are entries now | launcher |
| `packages/machines/tests/test_doctor.py::test_the_start_line_row_reads_turns_start_list` | a `warn` row when machines is off the list | machines (stage B6) |
| `packages/machines/tests/test_start.py::test_turns_counts_the_line_on_the_start_list_and_none_off_it` | no row in the count when machines is off the list | machines |
| `packages/memory/tests/test_doctor.py::test_the_start_row_reads_turns_start_list` | a `warn` row when memory is off the list | memory (stage B6) |
| `packages/rounds/tests/test_start_preview.py::test_off_the_start_list_turns_names_rounds_unlisted_and_counts_the_skill` | `'rounds' in cost.unlisted` with rounds off the list | rounds (stage B7) |

The launcher's source reads the plan and the count by name and stays right: its
"off for every agent" line now names fleet and turns only. Its browser tests on the
landing list (`test_browser_agents.py`, `test_browser_home_sheet.py`,
`test_browser_start_cost.py`) were not run; `test_browser_start_cost.py` feeds the page a
made-up count, so I expect nothing of it.

## Decisions the design left open

1. **An unlisted entry's kept text is accounted in the plan as the start holds it.**
   Weight: medium. The old docstring said kept lengths for a name off the list are
   ignored, which was true while such a package was no entry. The launcher asks the plan
   how much kept text its own entry holds (`kept_room`); with an unlisted launcher as an
   entry and its kept length ignored, that would read 0 and the launcher would warn
   wrongly. So `kept_chars` of an unlisted listener entry takes its room after the listed
   entries' kept text, and the listed entries share what is left, as `_share_start`
   does. This is the one case where listed numbers differ from before, and before it
   could not arise. Forecloses nothing.
2. **`StartCost.unlisted` narrowed, not emptied.** Weight: medium. The launcher prints
   it as "off for every agent", which the brief says must stop being said of a package
   off the list. Keeping the field for the modules no start asks while unlisted keeps
   the launcher's sentence true without touching the launcher. Its tests in comms and
   rounds that expect their own package there fail (above).
3. **A preview cannot say which of its text is a `Line`.** Weight: medium, for B7 and B8.
   `StartPart` has no such field, and the design names none. The count takes a package's
   line from its announcement only. For rounds and services, whose row will answer a
   `Line` (`START_LINE = "row"`), the count will take the preview's text as the
   package's own entry, where a start puts the line in the block and the rest under it
   as facts: a few characters' difference and another place in the room's steps. A field
   on `StartPart` would close it; I left it out as surface the design did not ask for.
4. **A new kind, `line`,** for an entry that is a constant line alone. Weight: small.
   `kind` had three values; a reader that switches on it meets a fourth. The launcher
   and the two doctors read entries by name. B2's decision 11 is closed by it: a listed
   package with a constant line and no start row is an entry now, not "registers no
   start row".
5. **`start.left_out` wins over `off` in the reason**, and `whole_by_off` in the count is
   worked out with the setting's names still off, since no launch brings them back.
   Weight: small.
6. **`is_cut` is true for a line that is left out** (0 characters of some), beside
   `has_no_room`. Weight: small. A reader that prints "cut" for it may want
   `has_no_room` first.
7. **A row's characters are the package's own**: its line as written and its facts. The
   block's header, its line breaks and the separators count in `used_chars` only, as
   separators always did. Weight: small.
8. **A package off the list with a start row, no preview and no size on record is
   unknown.** Weight: small. The start's size record still holds only the list's entries
   (B2's decision 9), and I did not widen it: B2's tests pin it. Every package in the
   repo with a start row has a preview, so this needs a third-party package to show.
9. **A package whose preview is unknown gives the count no line either**, though a start
   would still put its constant line in the block. Weight: small.
10. **`start_plan` reads the announcements at each call** to know the constant lines.
    Measured here on the real packages: 115 to 129 ms a call, where B2 measured about
    90 ms for the read alone. The launcher calls `start_plan` more than once for a
    launch. Weight: small to medium; a cache per process would cost a page that runs for
    days its view of a newly installed package, so I left it for the lead.
11. **The doctor names what `start.left_out` silences** in its `start list` row. Weight:
    small; the brief did not ask, and the plan says the same.
12. **With no skill here**: I followed CONTRIBUTING.md for names (`is_unlisted`,
    `has_no_room`, `no_room_line_chars`, keyword-only bools), for the changelog and for
    additions to lists. For module shaping I kept to "add, don't change": every new
    field has a default, new constants are exported under their own names, and no
    existing field changed its type. Commit messages are a subject and a plain body with
    `[skip ci]` last, and no Commit-Check line, since `moxi repo rules` is not here.

No new restriction and no lost capability beyond the design's own.

## Switches and deploy steps for the lead

- No setting is added by this build, so there is no switch to record. (I could not run
  `moxi rounds switch` in any case.)
- At the merge with main: turns' interface 21 if main's highest is still 20, else the
  next free number, in the five places named at the top.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout. 732 MB with
`.git` (148 MB of it), 35,102 files outside `.git`. Its clone was done before my first
command, so I can't time it; its files are stamped 12:42:52 to 12:42:54 UTC. Read:
`cloud-prompt-b12.md` (whole), `brief-b12-build-1.md` (whole), `base-b12-1.md` (whole;
it holds `b12-lead-brief.md` and `design-v7-b12.md` word for word, which I checked by
comparing the files, so those two were read there), `b12-slices.txt`,
`b12-landing-list.md`, `b2-build.md` (whole), `lead-notes.md` (the lines on B12 and the
B2 hand-in entries), `design.md` (the builds entry for B12, the commitments on the start
count, and a search for what it says of previews), `b2-hand-in-cloud.md` (its head). No
file I was sent to was missing.

**What this session could not do.**
- rounds commands: no claim, next, check, merge-target, finish or switch.
- Test machines: no mini-2, no mac-1; the Windows and macOS runs are owed (commands in
  the Hand-in section).
- The commit step: no `moxi repo rules`, so no Commit-Check line.
- Skills: none; see decision 12.
- Firefox and WebKit runs, a render set, and a look at a render test's picture: not
  tried. This build changes no page's files.

**Installed or worked around.**
- uv's `native-tls`, the `checker` user, the certificate copy, tini: 4 s.
- `uv sync --locked` as `checker`: under two minutes, beside my reading.
- Chromium: the image has revision 1243 and Playwright asks for 1248; symlinks under
  `/home/checker/.cache/ms-playwright` made it start. A minute.
- My first runner changed every file's owner before each run, and uv then rebuilt all
  the workspace packages each time (a few seconds a run, about ten runs). I changed it
  to touch only files not owned by `checker`.
- A foreground command here was moved to the background at 2 minutes, not 10, so every
  run over about 100 s went detached with a log, and I waited on the log.
- The hung first whole-suite run: 22 minutes, and about 5 more trying to read the stuck
  worker with gdb, which gave nothing.

**Times (UTC, 2026-12-29).** First command 12:42:57. Last code push: `cd436672` at
13:43:46; this report's push follows the token count below within a few minutes. Of
about 77 minutes of wall time, test and check runs took about 52: the two whole-suite
runs 22.4 and 12.2 minutes, the browser tests 3.6, the static check and lint 3.8, the
five repeats 2, the other packages' files 4, and the smaller runs and the names, refs
and ruff checks before each commit the rest.

**Tokens** (this session's transcript, the one `.jsonl` under
`/root/.claude/projects/-home-user`, each assistant message id once), taken at
13:58:44 UTC: input_tokens 190, cache_read_input_tokens 24544556, cache_creation_input_tokens 293140, output_tokens 109161, requests 101.

## Hand-in

state: done
left: none
owed: the cloud check at the tip
owed: Windows and macOS, from the repository's root at the tip: `uv run --locked python -m pytest packages/turns/tests/test_start_plan_asked.py packages/turns/tests/test_start_count_room.py packages/turns/tests/test_start_cost.py packages/turns/tests/test_doctor.py packages/turns/tests/test_listeners.py packages/turns/tests/test_start_text_off.py packages/turns/tests/test_start_block.py packages/turns/tests/test_start_room.py -n 2`
owed: Firefox and WebKit for turns' browser tests, which this build did not change: `uv run --locked python -m pytest packages/turns -m browser -n 2` with each browser
owed: six tests of other packages that pin what this build changes need their expectations changed, or their stage landed with it: comms `test_start_preview.py::test_comms_off_the_start_list_still_counts_on_codex_and_is_unlisted_on_claude`; launcher `test_start_kept.py::test_a_text_the_launch_goes_without_leaves_its_room_to_the_kept_text`; machines `test_doctor.py::test_the_start_line_row_reads_turns_start_list` and `test_start.py::test_turns_counts_the_line_on_the_start_list_and_none_off_it`; memory `test_doctor.py::test_the_start_row_reads_turns_start_list`; rounds `test_start_preview.py::test_off_the_start_list_turns_names_rounds_unlisted_and_counts_the_skill`
owed: the launcher's three browser files on the landing list, not run here: `uv run --locked python -m pytest packages/launcher/tests/test_browser_agents.py packages/launcher/tests/test_browser_home_sheet.py packages/launcher/tests/test_browser_start_cost.py -m browser -n 2`
owed: turns' interface 21 checked against main's highest at the merge

All four slices are in, in the commits of the table at the top, with one wording fix
after S4. Nothing is uncommitted but this report. turns' whole suite passed at the tip
of S4 (7908 passed, 44 skipped) after one run that hung and was not reproduced. The
builder does not finish: the lead queues the check and the finish, and decides who
changes the six tests of the other packages.
