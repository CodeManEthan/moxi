# B14 `start-parted-text`: build report (cloud session)

Branch `claude/cloud-build-slp-b14`, base `236aa494cafedd43f5c8199bbb1876299e8bec41`. One package changed: `packages/turns`.
No other package is touched.

## S1: PartedText, read, shared as plain text, the taking-out after the room is shared

Commit `b3a9afb9`.

Built:
- `results.PartedText(text, parts, instead)`, a frozen dataclass beside `KeptText` and `Line`, in `results.__all__`
  and in the package's lazy exports (`moxi_turns.PartedText`), each in sorted place.
- `listeners._start_answer` reads it, alone or in a list, as plain text (its `text`), and returns beside each plain
  text the `PartedText` it came as (a fourth list). A late or failing answer is no answer, as for any answer; a
  `PartedText` whose `text` is not a non-empty string gives nothing. At a prompt it is no answer.
- `_joined_plain` joins an entry's rows' plain texts as before and records where each `PartedText`'s text begins in
  the joined text; `StartSaid` carries that as `parted`.
- Steps 1 to 4 of `_share_start` are unchanged: they see the plain text only. After them, `_taken_out` works on what
  each listed entry's plain piece and each unlisted own entry was given (after any cut): for each `PartedText`, the
  pieces of the packages whose line stands in this start's block (`rest.lines`) are found at their first place in
  `text`, kept only where the given text still holds the same characters there, and taken out; `instead` stands once
  where the first was. The block, the mark and every other entry are built exactly as before.
- Lead calls: `instead` is put on a line of its own: a line break is added after it where it has none and something
  follows within the entry, and before it where the piece did not start a line. A name that is no package, a piece
  not found in `text`, two pieces that overlap (both of them), and a piece that is not a non-empty string are never
  taken out, with no error. Two rows of one package are each handled by themselves. Kept text and `Line` are as they
  are. Nothing in turns names fleet.

Tests (`packages/turns/tests/test_start_parted.py`, all through `listeners.ask` on a start event with stand-in rows,
the real start path): a constant line's and a row's `Line`'s piece go and the sentence stands once on its own line
in the first one's place; the sentence at the first piece and not a later one; no doubled line break; none after the
last piece; a mid-line piece; the piece stays for a package that is off, silent, failing, or with plain text and no
line; the piece stays for a line with no room on full starts (a sweep of totals: a row stands exactly when its
package's line is not placed); a piece the cut broke stays while one before the cut goes; for a listed, a
listed-after-a-line, an unlisted and an unlisted-after-a-listed row, over a sweep of totals, the start is character
for character the start with the row's plain text with only the placed pieces taken out (`_taken`), so every other
entry and line is the same; two rows of one package; names, missing and overlapping pieces; malformed values; only
plain text has parts; facts under a line keep their pieces; no answer at a prompt; a taking-out that would lengthen
the text is not done. No test waits for a time (the late case is left to the existing `test_start_block.py` case,
since a late answer reads through the same path as a failing one), and none names a machine, a home path or a project.

Run: `test_start_parted.py`, `test_start_room.py`, `test_start_block.py`: 76 passed. ruff and `moxi-dev check --only
names` clean.

What the next slice must know: the count never reads a row's answer; only the record of sizes does.

## S2: the count and the preview; interface 21

Commit `0832ef18`.

Built: `module.INTERFACES` gains 21, with its comment line. Pin in `tests/test_doctor.py` updated; the base's test in
`test_start_block.py` that pinned `max(INTERFACES) == 20` now asks only that 20 is offered. Interface number taken:
**21**, the next after the base's highest (20), as the cloud prompt says. B12, handed in at 33f5b5e1b7 and not on
main, also took 21 (lead-notes): whichever lands second must take 22 and move the pin and the comment line.

The count and the preview: outside a start turns never calls a start row: `start_plan` runs nothing, and the start
count reads each package's preview (`StartPart`s) or, for an entry with no preview, the record of the last start's
sizes. That record is written from the entry's plain text before the taking-out, so it holds the whole `text`; no
code change was needed there. Test: a listed package answering a `PartedText` beside a placed line records
`len(text)` and the start count's row for it gives `len(text)`, while the start itself had the piece taken out.

Run: `test_start_parted.py`, `test_start_block.py`, `test_doctor.py`, `test_start_sizes.py`: 135 passed, 1 skipped.

## S3: README, docstrings, changelog

Commit `ea4c97c0`.

Built: README's start-list text gains a paragraph on `PartedText` (interface 21); the package docstring's usage list
gains the value; the listeners module text names it among a `start` row's answers and says the step after the room
is shared; the changelog's Unreleased section gains an entry.

## Tests and checks before hand-in (at the S3 tree)

- turns whole suite, `-v -n 2`: it stood still at 90% for 5 minutes inside `test_guards_one_call.py` with both
  workers idle, as the cloud prompt said it had twice before; I stopped it. Up to then: 7168 passed, 38 skipped, 0
  failed. Then each file not yet wholly run, by itself: `test_guards_one_call` 31 passed, `test_guards_one_call_table`
  272, `test_guards_pi` 294, `test_opencode_host_process` 29, `test_opencode_plugin` 97 passed 2 skipped,
  `test_opencode_server` 6, `test_own_files` 178 passed 4 skipped, `test_page` 110, `test_shipped_guards` 460. No red.
- turns browser tests in Chromium (`-m browser -n 2`): 86 passed.
- Other packages' tests that read turns' start code (b14-landing-list.md), one package per run: comms 152, directories
  22, fleet 21, launcher (non-browser files) 353, machines 36, memory 69, notes 32, remote 2, rounds 108, usage 401,
  all passed; launcher's three browser files in Chromium: 84 passed.
- `moxi-dev check --static`: exit 0 (refs, names, ruff, release, pronouns, machine, times, reads, starts pass).
- `moxi-dev check --only lint packages/turns`: pass.
- No timed test was added or changed: no five-times run is owed.

## Decisions the design left open

1. **A taking-out that would make the text longer is not done** (weight: medium). `instead` can be longer than the
   pieces it replaces; with one short piece taken out the start would grow, and past a full start's total. The design
   says "the start only gets shorter", so a value whose taking-out would lengthen the entry's text is left whole.
   Forecloses nothing; for fleet it means that when only one module's line is placed and its row is shorter than the
   sentence, the whole list stays and the sentence does not appear. If the lead wants the sentence then, the rule
   could instead use the start's spare room; that is a small change in `_taken_out`.
2. **Pieces in facts stay** (weight: low). Plain text an unlisted package gives beside its own `Line` becomes
   indented facts; the pieces no longer stand whole there, so none is taken out. fleet's row is `listed_only` and
   never takes this path. Forecloses nothing.
3. **A line break before `instead` too** (weight: low). The lead call adds one after it; I also add one before it
   where the first piece did not start a line, so it is always on a line of its own. No line break is added after it
   when nothing of the entry follows, so no blank line runs into the separator.
4. **Overlap takes out neither piece** (weight: low), and a piece is looked for at its first place in `text`.
5. **The count needed no code** (weight: low): no reader outside a start reads a row's answer; the record of sizes
   already counts the whole text.
6. **Interface 21** taken; B12 also took 21 (see S2).

No switch was added. No deploy step.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the moxi checkout; 735M, 35248 files. Its clone was there before my
  first command, so I can't tell how long it took. Files read: `notes/designs/start-line-per-package/`
  `cloud-prompt-b14.md`, `brief-b14-build-1.md`, `base-b14-1.md`, `b14-lead-brief.md`, `note-b14.md` (the same
  text as the lead brief), `b14-slices.txt`, `b14-landing-list.md`, `design-v13-b14.md`, and in `lead-notes.md` and
  `design.md` only the lines naming B14 or PartedText (grep). Files I was sent to that were not there: none. The
  brief also sends to earlier stages' build reports and the module-shaping skill; I read no other stage's report, as
  none bears on turns' start sharing beyond what the lead brief states.
- Could not do here: the rounds commands (claim, next, check, merge-target, finish, switch; no round store); Windows
  and macOS runs (no mini-2, no mac-1); `moxi repo rules` and its Commit-Check trailer (committed with plain messages
  ending `[skip ci]`); the commit and module-shaping skills (I followed CONTRIBUTING.md's sorted-list and naming rules
  and the repo's commit style instead: a `package: what` subject and a plain body).
- Installed or worked around: uv's native-tls setting, a `checker` user, uv and the CA bundle copied, tini from apt
  (about 1 minute together); Playwright asked for Chromium revision 1248 and the preinstalled one is 1243, symlinked
  under that name (about 1 minute); the whole suite's stall at 90% (about 6 minutes lost waiting for the 5-minute
  mark, then about 3 minutes running the rest by file).
- Times (UTC): first command 14:45:43; last push at the report commit, about 15:41. Test and check runs took about
  45 of the 55 minutes of wall time (whole suite 25, rest by file 3, browser 3 + 3.5, static check 3, other packages'
  tests 1.5, slice runs about 2, sync and the rest the remainder).
- Tokens, taken at 15:40:02 UTC from this session's transcript (`/root/.claude/projects/-home-user/*.jsonl`, the
  newest), once per message id: input 138, cache read 10,004,072, cache creation 165,174, output 47,016; 73 requests.

## Hand-in

state: done
left: none
owed: Windows run on mini-2 of the changed tests: `uv run --locked python -m pytest packages/turns/tests/test_start_parted.py packages/turns/tests/test_start_block.py packages/turns/tests/test_start_room.py packages/turns/tests/test_start_sizes.py packages/turns/tests/test_doctor.py -n 2`
owed: macOS run on mac-1 of the same: `uv run --locked python -m pytest packages/turns/tests/test_start_parted.py packages/turns/tests/test_start_block.py packages/turns/tests/test_start_room.py packages/turns/tests/test_start_sizes.py packages/turns/tests/test_doctor.py -n 2`
owed: turns' browser tests in Firefox and WebKit: `uv run --locked python -m pytest packages/turns -m browser -n 2 --browser firefox --browser webkit`
owed: the scoped check at the tip: `moxi rounds check moxi/start-line-per-package B14 --wait` (the lead or the queue)
owed: the interface number: B12 also took 21; whichever of B12 and B14 lands second moves to 22 with the pin in `packages/turns/tests/test_doctor.py`

All three slices are built and pushed: S1 `b3a9afb9`, S2 `0832ef18`, S3 `ea4c97c0`. No page files changed, so no
render test is owed. The builder does not finish: the lead queues it.
