# B1 build: `rounds open --asked PTR`

The build report the brief asks for (b1-build.md in the round's folder), written here
because this build ran in a cloud session. Base da7565c944532844c8d28bc18b16f7f2a4a31796,
branch `claude/cloud-build-afn-b1`. The brief's branch name is `asked-for-now`.

## S1: `--asked PTR` beside `--broken`

**Commits:**

- e161bfa29 `rounds: open --asked PTR takes what the person asked for now past the small-fix list`
- 0ff4b378e `rounds: the api's list row and the index's derived count pin asked too`: two more
  pin tests the whole-suite run found

No slice was committed on the branch before them.

**What it built.** One package, rounds. `--asked` is a second reason beside `--broken`,
through the same code. There is no new store, setting or notice kind.

- `small_fixes.py`:
  - `OPENED_ASKED = "asked"`.
  - `check_broken(broken, proof, asked)` refuses `--broken` given with `--asked`, as a
    usage error (exit 2) before anything is read.
  - `broken_options(..., asked=True)` gives `--flow F --asked PTR`, with
    `--checklist none` where the project has a checklist.
  - `_refusal` now takes `settings` and the round's own project, and names all three
    ways: put it on the list (`fix add`); or, for what the person asked to have now,
    `--flow fix --asked PTR`; or, for a fix to something broken now, `--broken ...`.
    That covers both the opening refusal and the commission refusals (two kinds: a
    group's other stage, and a fix-only round with no group).
  - `opening_unmet(..., asked=)`: `--asked` with a flow that has a design step, or whose
    checklist marks step it up to one, is refused in the same words as `--broken`, with
    only the flag's name changed. Its pointer is checked by `pointers.unmet`, the same
    function and refusal that `--record` uses.
  - `opened_fields(..., asked=)` writes `asked`. `commission_unmet` lets a round
    through when its opening carries a string `asked`.
  - New: `asked_of(state)` (the pointer or None; an older log has none),
    `asked_line` (`asked for now, record PTR`) and `tell_asked`. `tell_asked` tells the
    project's lead under the same key as `--broken`, `("broken", ROUND)`, so the
    existing retry pass (`TELL_BROKEN`) covers it.
  - `broken_items` also gives the index item `asked`, `{"asked": PTR}`, beside
    `opening`.
- `opening.py`: `open_round(..., asked=)` passes it to the check, the checklist
  refusal's whole command, `opening_unmet` and `opened_fields`, and tells the lead.
- `cli.py`: `--asked PTR` with its help. The help says in one sentence that it is for
  what the person asked to have now, and that an agent's own find goes on the list,
  however small. The usage line and the paragraph on small fixes also changed. The
  opening prints `asked for now, record PTR` and whether the lead was told.
- `showing.py`: `asked` in `show --json`'s head, right after `broken`, and the
  `asked for now, record PTR` line in `show`.
- `listing.py`: `asked` on the row and in its JSON (the pointer or null), read from the
  index's `broken` kind under id `asked`. `broken` now leaves that id out. The list's
  text row also carries the line.
- `index.py`: `DERIVED` goes from 52 to 53, so rows an older version made are stale and
  are made again (the index's own rule for a new item). The kind's comment is updated.
- `events.py`: `asked` is added to `round.opened`'s fields, with its comment.
- `commissioning.py`: docstring.
- `settings.toml`: the `small_fixes` doc names `--asked`.
- README (the open row, the Small fixes section and the `defaults.small_fixes` row) and
  CHANGELOG (a new top bullet under Unreleased).

No shipped skill and no output of `rounds next` names `--broken`, so none changed.
I grepped all of packages/ for `--broken`.

**Tests**, all in packages/rounds/tests:

- `test_small_fixes.py`, new:
  - `test_asked_opens_records_shows_lists_commissions_and_tells_the_lead`: open, the
    event, `show`, `show --json`, `list`, `list --json`, the commission and the lead's
    message.
  - `test_asked_with_broken_a_design_step_or_a_wrong_pointer_is_refused[with broken|no known shape|a flow with a design]`.
  - `test_asked_and_broken_with_a_design_step_are_refused_in_the_same_words`.
  - `test_an_asked_opening_that_lacks_checklist_none_is_given_the_whole_command`.
  - `test_the_help_says_asked_is_for_what_the_person_asked_to_have_now`.
  - `test_an_older_log_without_asked_reads_as_before`: a hand-written `round.opened`
    with no `asked` key. It reads as before in show, show --json and the list's JSON,
    and is commissioned.
  - `test_an_index_row_made_before_asked_is_made_again`: a row made under the older
    `DERIVED`, with no `asked` item, doesn't hide the key.
  - `test_what_the_person_asked_for_now_is_built_from_any_projects_round[proj-a|proj-b]`.
- `test_small_fixes.py`, changed: `test_with_grouped_an_opening_in_a_fix_only_flow_is_refused_with_the_add_command`
  and `test_a_round_of_another_project_is_refused_a_build_in_a_grouped_one` now also
  assert that the refusal names `--asked PTR`. Grouped without either is refused as
  before and names both ways, at open and at the commission.
- `test_show.py::test_a_round_just_opened_is_shown_with_what_it_is_for_and_its_flow`
  and `test_list.py::test_the_rounds_as_data_are_the_rounds_as_lines` pin the key sets
  of show's head and the list's row, so they now include `asked`.
- `test_api.py::test_the_calls_hold_what_the_rounds_hold` (the rounds call's row) and
  `test_references.py::test_the_index_body_lists_them_and_rows_are_derived_again`
  (`DERIVED == 53`) pin the same sets, in the second commit.

**Runs** (Linux cloud container, 4 cores, -n 2, all as the non-root user `checker`):

- `test_small_fixes.py`: 148 passed, 18.6 s (before the pinned-shape fixes).
- test_open, test_show, test_list, test_index, test_events, test_checklist_marks and
  test_checklist_step_up: 478 passed and 2 failed. The 2 were the pinned key sets of
  show and list, which the change itself broke; I fixed them in the same commit.
  test_show then passed alone, 53 passed, and test_open, test_show and test_list
  together gave 196 passed before that last fix.
- `test_show.py::test_a_round_just_opened_is_shown_with_what_it_is_for_and_its_flow`
  passed at the base (stashed tree), which confirmed the failure was mine.
- `ruff check` on every touched .py: pass. `moxi-dev check --only names packages/rounds`:
  pass.
- `moxi-dev check --static`: tags, refs, names, ruff, release, pronouns, machine, times,
  reads and starts all pass, exit 0, 190.8 s.
- `moxi-dev check --only lint packages/rounds`: import contracts 3 kept, deptry clean,
  exit 0.
- **Whole rounds suite** at e161bfa29, `uv run --locked python -m pytest packages/rounds -n 2`:
  13,258 passed, 70 failed and 7 skipped in 1,591.6 s.
  - 2 of the 70 were the pins `test_api.py::test_the_calls_hold_what_the_rounds_hold`
    and `test_references.py::test_the_index_body_lists_them_and_rows_are_derived_again`.
    I fixed them in 0ff4b378e, and the two files then gave 66 passed.
  - The other 68 are all in `test_rule.py`, and they are **red at the base as well**:
    68 failed and 102 passed with the tree checked out at da7565c.
    `moxi rounds rule ROUND --text ... --record ... Q1` gives `unrecognized arguments:
    Q1` under this container's Python 3.12.3 argparse, where options come before the
    positional. That comes from this container, not from this change, and I did not
    mend it.
  - The run started detached, so the tests that need a terminal ran too.
- **Browser tests of rounds** at 0ff4b378e, Chromium,
  `uv run --locked python -m pytest packages/rounds -m browser -n 2`: 246 passed in
  656.3 s, in one part (under 25 minutes).
  The first try errored all 246 before any test ran: Playwright asked for revision
  1248 and only 1243 is preinstalled. I symlinked 1243 under the name 1248 and ran it
  again.

**What the next slice must know.** There is none: this is the only slice of B1.

## Decisions the design left open

- **The pointer's refusal names "where the operator said it".** That is
  `pointers.unmet`'s default, word for word what `--record` says. The note asks for
  "the same function ... with its refusal", so I kept the default and didn't add a
  `names=` of its own. Weight: minor, wording only. Forecloses nothing.
- **`--broken` with `--asked` is a usage error (exit 2) from `check_broken`.** It is not
  an unmet gate (exit 3). It sits beside the existing `--broken`/`--proof` pairing,
  which is also exit 2. Minor. Forecloses nothing.
- **The lead's message for `--asked` uses the key `("broken", ROUND)`.** That is the
  same key `--broken` uses, so the existing retry prefix covers it ("no new notice of
  its own kind"). The key's name stays `broken`. Minor. A later rename of the key would
  need the retry prefixes to change with it.
- **The index carries `asked` as a second item of the existing `broken` kind**, under
  id `asked`, not as a new kind. `DERIVED` is bumped by one so older rows are made
  again. Minor. Forecloses nothing.
- **`show --json` puts `asked` right after `broken` in its head**, and the list's JSON
  row does the same. Two tests pin key order or key sets and were updated. Minor.

No switch was added, and there is no deploy step: the index rows are made again by
themselves.

## The cloud session

- **The notes copy:** /home/user/moxi-notes, beside the moxi checkout. 803M, 38,324
  files (outside .git). It was cloned before this session started, so I can't tell how
  long the clone took. Files I read, all in notes/designs/asked-for-now:
  - cloud-prompt-b1.md
  - brief-b1-build-1.md
  - note-b1.md
  - design.md
  - lead-notes.md
  - round-note.md
  - slices-b1.txt
  - base-b1-1.md
  - the first 3 KB of queue-afn-b1-vb1.md (the checker's brief, only to look)
  - versions/ (listed, not read)
- **Named and not in the copy:**
  - b1-build.md, the report itself. It doesn't exist yet and no earlier slice was
    built, so nothing was lost.
  - The module-shaping skill, named by the checklist mark. It isn't here, see below.
  - "the earlier stages' build reports". There are none: B1 is the round's only stage.
- **What this session could not do that a builder on the lead's computer does:**
  - The rounds commands (claim, next, check, merge-target, finish, switch): there is no
    round store here. No switch to record.
  - The test machines: mini-2 (Windows) and mac-1 (macOS) can't be reached.
  - The commit step: there is no `moxi repo rules`, so no Commit-Check trailer. Each
    message ends in `[skip ci]` instead.
  - Skills: no module-shaping skill and no commit skill. Without module-shaping, I went
    by CONTRIBUTING.md:
    - The new public surface is one flag, `--asked`, and three exported functions
      (`asked_of`, `asked_line`, `tell_asked`), all named like their `broken` siblings.
    - The new JSON key, `asked`, has no unit and no verb.
    - `__all__` in small_fixes is not a keep-sorted list, so I added to it as written.
    - A bool parameter (`broken_options(asked=)`) is keyword-only.
  - Firefox and WebKit runs, a render set and a look at render pictures.
- **What I had to install or work around:**
  - uv's native-tls, the checker user, uv and the CA bundle copied, and tini: about
    1 min, run beside reading.
  - Chromium symlinked under /home/checker/.cache/ms-playwright: under 1 min. That
    includes the second link, the preinstalled revision 1243 under the name 1248, plus
    one wasted 30 s browser run before it.
  - The first `uv run` built every package: about 1 min.
  - I started a baseline run of the whole rounds suite and stopped it at about 9%,
    after about 6 min. At that pace it would have taken most of an hour and held up
    every other run, so base checks were done for single red tests by stashing instead.
  - The harness moves foreground commands past 120 s to the background, so long waits
    were split into shorter ones.
  - The local `main` ref was set to the base commit, because `moxi-dev check` compares
    with `main` and GitHub's main is old. It was not pushed.
- **Times (UTC):** first command 2026-12-31 01:59:32; last push, of this report,
  about 02:55. Test and check runs took about 50 of the 56 minutes of wall time:
  - the stopped baseline, 6 min
  - the whole suite, 26.5 min
  - browser, 11 min
  - static, 3 min
  - the small runs and base checks, about 4 min

  Reading and editing went on beside them.
- **Tokens:** taken at 2026-12-31 02:42:45 UTC from
  /root/.claude/projects/-home-user/<session>.jsonl, summed once per message id:
  - input_tokens 169
  - cache_read_input_tokens 11,891,928
  - cache_creation_input_tokens 148,033
  - output_tokens 42,443
  - 90 requests

  This is before the last steps, so the final figures are somewhat higher.

## Hand-in

state: done
left: none
owed: Windows run on mini-2, from the checkout: uv run --locked python -m pytest packages/rounds/tests/test_small_fixes.py packages/rounds/tests/test_show.py packages/rounds/tests/test_list.py packages/rounds/tests/test_api.py packages/rounds/tests/test_references.py -n 2
owed: macOS run on mac-1, the same command: uv run --locked python -m pytest packages/rounds/tests/test_small_fixes.py packages/rounds/tests/test_show.py packages/rounds/tests/test_list.py packages/rounds/tests/test_api.py packages/rounds/tests/test_references.py -n 2
owed: rounds' browser tests in Firefox: uv run --locked --all-packages --all-extras pytest packages/rounds -m browser --ui-browser firefox -n 2
owed: rounds' browser tests in WebKit: uv run --locked --all-packages --all-extras pytest packages/rounds -m browser --ui-browser webkit -n 2
owed: the render set at the tip: moxi rounds render (the lead's computer, before the first check)
owed: moxi rounds check moxi/asked-for-now B1 --wait, by the lead or the queue; the finish is the lead's to queue

The one slice of B1 is built and pushed: e161bfa29, then 0ff4b378e, on claude/cloud-build-afn-b1, whose base is da7565c. No page files changed (no web/, page.py or pagehandlers.py), so no render test is added. No switch and no deploy step. The 68 test_rule.py failures are red at the base too in this container (argparse of Python 3.12.3). Read them on the lead's computer before taking them as real.
