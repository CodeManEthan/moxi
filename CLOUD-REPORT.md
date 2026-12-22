effort: high

# Cloud report: generic commands say when `--said` is added

Start commit: `79256da3b879879e864734477ea6dd89a5a2ce2d` (taken as given; branch
`claude/cloud-rw-b7-ruling-words-generic-commands`).

## What was already there

The start commit already copies the operator's words from a comms message and refuses
`--said` beside a comms pointer (`heard.py`, `ruling.py`, the README's "The operator's
words"). None of that changed. What `rule` accepts, refuses, stores and exits with is the
same. There is no new interface number and no store step.

## What was built (one commit, 13 files, all in packages/rounds)

Every command rounds prints with a bare `PTR` and a sentence now writes
`--text TEXT [--said SAID unless PTR is comms:<digits>]` where it wrote
`--text TEXT --said SAID`. The rest of each command is unchanged.

- `src/moxi_rounds/corrections.py`: new constant `TEXT_AND_SAID = " --text TEXT [--said
  SAID unless PTR is comms:<digits>]"`, added to `__all__`. This is now the only place
  that holds the string. It lives here because ruling.py and board.py already import
  corrections, steps.py can import it without a loop (corrections imports only builds,
  ending, flows, questions), and the lead asked for no new file. `_rule_it_again` (the fix
  of a refused correction) uses it.
- `src/moxi_rounds/ruling.py`: `TEXT_AND_SAID` is now `corrections.TEXT_AND_SAID`. The
  name and its `__all__` entry stay, so all of ruling's own fixes pick up the new words.
  There are two fixes that use it in a sentence without `--record PTR`: "say what was
  ruled with ..." and "say what the operator answered with ...". Both now add ", where
  PTR is the pointer given to --record" (a private `_PTR_IS`).
- `src/moxi_rounds/steps.py`: `answer()` uses the constant. corrections is added to the
  package import in sorted place. This changes the hold lines in `next`, `show`, the
  docket's `then:` and the round note.
- `src/moxi_rounds/board.py`: `answer_line()` for a question uses the constant (the
  board's `answer` field).
- `README.md`: the five `rule` rows of the command table near the top that showed
  `--said SAID` (plain, standing, answer, decision, switch). Nothing further down
  changed.
- `CHANGELOG.md`: one bullet, placed right after the first bullet under `## Unreleased`,
  as the lead asked.
- Pins updated (exact replacement, each still a whole-line or substring comparison as it
  was): `tests/test_corrections.py`, `tests/test_steps.py`, `tests/test_show.py`,
  `tests/test_next.py`, `tests/test_commission.py`, `tests/test_rendering.py`,
  `tests/test_rule.py`.
- `tests/test_page_answers.py`: not touched, as asked. It stays green (its one pinned
  command comes from pageacts.py).

## Tests added

- `test_next.py::test_a_printed_answer_records_from_a_comms_message_or_with_said_beside_a_moment`
  runs one printed command both ways, using the shipped `rule` reading the fake comms
  (`real_heard`). It takes the printed `then:` lines for two questions and checks them
  as whole lines. Q1 is run with a comms message that carries the operator's words and
  no `--said`: the ruling records `said` composed from the message, with
  `said_from == "message"`. Q2 is run with a session moment and `--said`: it records the
  typed words, with `said_from == "typed"`. Comms is read only for Q1.
- `test_rule.py::test_a_ruling_with_no_sentence_says_what_ptr_is_in_its_fix` (2 cases:
  a plain ruling and an answer). It pins the whole fix of the two sentence-shaped fixes,
  which no test pinned before, and checks that nothing is written.
- None of these waits on time, a process or a socket, so the five-times runs don't apply.

## Changes to test helpers (not pins)

`test_next.py`'s `do()` runs a printed command by splitting it with shlex. It now turns
`[--said SAID unless PTR is comms:<digits>]` into nothing when the `PTR` filled in is a
comms pointer, and into `--said SAID` otherwise. This needed a new import (`heard`,
`pointers`, `operator_words`) and constants `MOMENT` and `SAID_UNLESS`. Three existing
calls ran a text answer with a comms pointer and relied on the stand-in moving `--said`
into the message. With the condition resolved there is no `--said` left to move, so those
three calls (in the round's design walk, the options test and the hold-lifting test) now
fill `SAID=SAID, PTR=MOMENT`. That is a one-line change at each call. Nothing was moved.

## The source search

`grep -rn --include=*.py -e "--said SAID" -e "said SAID" src/moxi_rounds` and
`grep -rn --include=*.py -e "--said {" src/moxi_rounds` found:

- `cli.py:38`: the usage line. Left as it is, per the lead.
- `answering.py:121`, `pageacts.py:437,441`: the other builder's files. Not touched.
- `ruling.py:399`: the "add --said SAID" refusal for a non-comms pointer with no words.
  Left as it is, per the lead.
- `decisions.py:21`: a module docstring giving the decision-ruling syntax. It prints
  nothing. Left alone because it is outside this stage's files and the syntax is still
  true.
- `corrections.py:80`: the new constant.

No other printed command puts `--said SAID` beside a bare `PTR`. Outside src/moxi_rounds,
`web/src/tray.ts:229,231` (the page's own tray commands) still write
`--text TEXT --said SAID ... --record PTR`. They are page sources, so they belong to the
other builder and were not touched.

## Readers of the generated texts

- `next` text and data: `lines()` in test_next.py checks `next_step.as_text(data) == text`
  on every read, and it holds.
- `test_next.py`'s `do()` splits and runs printed commands. It now resolves the condition,
  as described above.
- `test_scripted_round.py`'s `do()` splits a template and cuts it from the first word
  that starts with `[`. It only runs `--chose K` and decision answers, so it is green. If
  it ever ran a sentence answer, the cut would also drop `--record PTR`. Worth knowing if
  someone extends it.
- `show --json` `fix` and the round note's `- fix:` line: pinned in test_show.py and
  test_rendering.py, and green. Nothing measures their width.
- The board's `answer` field: the page schema (`page.py`) types it as a plain string with
  no limit. `web/src/model.ts:1250` copies it into the popover model, and no page code
  reads it back. The page builds its own commands in tray.ts.

## Suites run (packages/rounds, as a non-root user, umask 022)

- 7 pinned files before the fix: 38 failed (the pins), 517 passed.
- The same 7 files after the pins: 552 passed, 3 failed (test_next's run-the-command
  tests, before `do()` was taught the condition). Then test_next alone: 68 passed.
- Whole suite, during the work: 9716 passed, 1 failed, 5 skipped, 985.97 s.
- Whole suite on the committed tree: 9718 passed, 1 failed, 5 skipped, 962.23 s
  (wall 16m06s).
- test_rule, test_next, test_page_answers, test_check_slots: 638 passed, 1 skipped, 79 s.
  test_rule, test_next, test_page_answers: 308 passed, 28 s.
- Browser files (`test_browser_*.py` and `test_ci.py`): 229 passed, 12 s. These are not
  among the skips.

## Failures and their causes

- `test_check_slots.py::test_a_first_pid_match_carrying_another_tag_is_not_the_run`
  failed in both full runs (`run_alive` read True) and passed 4 of 4 times on its own. It
  watches a live process. Nothing it reads was changed (`git diff 79256da3b -- check_line
  check_slots` is empty). I put it down to load on this 4-core sandbox, so it is not
  this build's failure.
- Sandbox: the system Python 3.12.3 has an argparse bug: an optional positional after
  options (`rule TARGET --text ... Q1`) fails with "unrecognized arguments: Q1". About 100
  test_rule tests fail that way at the start commit too. All runs above used a
  uv-managed CPython 3.12.13, which does not have the bug. The lead's machines should
  behave the same as 3.12.13.

## Static checks (repo root)

- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames,
  release, pronouns, machine, times and reads all pass).
- `uv run --locked moxi-dev check --only lint`: exit 0 (sync pass, lint pass). The
  `_wmi` deptry finding did not come up.

## Scan

The first scan exited 3 with one hit: `session-pointer` on test_next.py's invented
`MOMENT` constant, which spelled a session moment whole. The constant is now joined from
two parts, the build commit was amended, and test_next was rerun (68 passed). The final
scan's exit code is in the final message: it runs after this report is committed.

## Decisions the design left open

- Where the one constant lives: corrections.py (minor, forecloses nothing). It is one of
  the four modules, and all four can import it without a loop. ruling.py keeps
  `TEXT_AND_SAID` as a name for the same object.
- How to say what PTR is in the two sentence-shaped fixes: ", where PTR is the pointer
  given to --record" (minor).
- Running a printed text answer in test_next with a comms pointer now needs words in the
  fake message. The three existing calls use a session moment and `--said` instead, and
  the new test covers the comms way (minor).

## Deploy steps

None: no config, settings or store migration.

## Before the local checks

- Owed on Windows and macOS: `tests/test_next.py` and `tests/test_rule.py`.
- The README and CHANGELOG edits are kept small and placed so they do not meet the other
  builder's (the command table rows only, and one CHANGELOG bullet after the first
  Unreleased bullet).
- test_commission.py, test_steps.py and test_next.py: only pinned lines changed, plus
  test_next's `do()` helper and the three call lines above.
