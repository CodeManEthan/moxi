# Cloud report: a plain ruling owes the round's kind, and the line that says where its work goes in

effort: high

Start commit: `f4b6b4cc9d02f4da81f6a1efc66c66d957e61a0d` (merge of `home-rounds-facts`, 2026-12-24), on
`claude/cloud-ul-b18-goes-in-at`.

## First: points left as the code has them

None. Every point of the text is built. Nothing at the start commit did any of it already
(`has_uncommissioned`, `owes_kind`, `goes_in_at` and `asks_kind` did not exist).

## What was built, file by file

Source (packages/rounds/src/moxi_rounds):

- `level_asks.py`: after `round_kind`, four functions: `kind_ruling(state)` (the newest
  standing ruling that names a kind, configured or not), `has_uncommissioned(state)` (the
  round has not ended, `ending.how`, and `stages.in_plan` holds a stage with `round` None
  and `stages.build_of` None), `owes_kind(state)` (that, and no `kind_ruling`; no
  settings), and `goes_in_at(state, *, configured, kinds)`, the line in all its forms.
  Module text: a paragraph **A kind owed**. Imports `ending` and `stages` (no cycle:
  neither imports `level_asks`). `__all__` takes the four, in sorted place.
- `ruling.py`: `rule(..., asks_kind=False)`. `Asked` gains `build_kind` and `asks_kind`.
  The gate `gives_a_kind` (read under the lock with the other gates, listed with whatever
  else is unmet) holds unless the caller asks, the ruling is plain (no item, not standing,
  no `--supersedes`), no kind is given, the settings hold kinds (`_configures_kinds`: a
  `kinds` table with any in it; a settings object without one, as a few tests pass,
  holds) and `level_asks.owes_kind`. The command each refusal prints is built by one
  inner `command(kind_flag)`: the pointer's gate and the new gate print
  `--build-kind KIND` where the kind is owed; `_plain`'s unknown-stage line now carries
  `_kind_flag` (the kind given, `KIND` where owed, else nothing). `Ruled.goes_in_at` is
  set by `_goes_in_at` from the state folded once after the write (that fold now also
  feeds `_kind_after`, whose parameter is the folded state): for an event with no
  `rules` (plain, a replacement included) or `rules` a `Q<n>`, when `kind_ruling` and
  `has_uncommissioned` hold; only then are levels and kinds read from settings. New
  public `kinds_owed(state, settings=None)`, the listed kinds when the round owes one,
  used by pageacts (see below). Module text (**The round's kind**), `Asked`, `Ruled` and
  `rule` docstrings.
- `kind_guards.py`: `listed(kinds)`, taken out of `unknown`, which now calls it;
  `__all__` takes it.
- `cli.py`: `_rule` passes `asks_kind=True`; `_recorded` appends `ruled.goes_in_at` after
  `_kind_lines`; `_declare_rule`'s description and `--build-kind`'s help say when the flag
  is needed and that an answer never needs it.
- `pageacts.py`: `KIND = "KIND"`; `OWED_KIND`, the message line under such a command;
  `_Held.kinds` (default None) filled by `_read` for a round through
  `ruling.kinds_owed(state, settings)`; `command` puts ` --build-kind KIND` before
  ` --record` for words on an item that is no question when `held.kinds` is set;
  `_words_lines` adds the `OWED_KIND` line under the `TEXT names ...` line; `_way`, for a
  correction of a taking back of a plain ruling in a round that owes a kind, gives the
  sentence with `--build-kind KIND` and the kinds. Docstrings of `_Held`, `command`,
  `_words_lines`.
- `corrections.py`: `_rule_it_again` puts ` --build-kind KIND` before ` --record` when the
  ruling first taken back was a plain one of a round (`/` in the name) that owes a kind;
  imports `level_asks` inside the function.
- `skills/moxi-rounds/SKILL.md`: one bullet under "Writing a ruling".

Docs: `README.md` (the two table rows; **A kind owed** after **The round's kind** in
"Urgency levels and kinds", with the refusal and the line's forms; a sentence and an
example under Rulings; "Acting from the page"; "In the Claude apps"), `CHANGELOG.md` (one
entry at the top of Unreleased).

Tests: `test_rule_kind.py`, `test_rule.py`, `test_page_answers.py`,
`test_connector_answer.py`, `test_corrections.py`, `test_commission_kind.py`.

Not foreseen by the text:

- `test_commission_kind.py` (a test file): the line's level against the commission's
  needs a git repo and the merge queue's fixtures (`repo`, `configure`, `declare`,
  `give_kind`), which live there; `test_rule_kind.py`'s fixture has no repo.
- `ruling.kinds_owed`: `test_kind_guards.py::test_only_the_commands_that_set_a_kind_import_the_guards`
  pins the modules that import `kind_guards` to commissioning, level_asks, marking and
  ruling. pageacts only lists kinds, so rather than add it to that set (and change the
  test's claim) pageacts reads the list through `ruling.kinds_owed`, which also shares
  `_configures_kinds` with the refusal.

## The exact texts

The refusal (shipped kinds, round `alpha/search`), exit 3, nothing written:

```text
moxi rounds rule: refused, with nothing written:
  - alpha/search has stages not yet commissioned and no kind for its work; the kinds are: red-main (critical): a fix to a red target, lander (critical): a fix to the lander or the merge queue, ruled (priority): work in a round the operator ruled a priority round, unblocks (priority): work that unblocks urgent work, work (normal): anything else, low (low): work that can wait behind every normal build, backlog (parked): backlog and design-only work; it never builds until released
    run: moxi rounds rule alpha/search --text TEXT [--said SAID unless PTR is comms:<digits>] --build-kind KIND --record PTR
```

Beside it, a missing pointer's line is `run: moxi rounds rule alpha/search --text TEXT
[--said SAID unless PTR is comms:<digits>] --build-kind KIND --record PTR`, and an unknown
stage's `run: moxi rounds rule alpha/search --text TEXT [--said SAID unless PTR is
comms:<digits>] --build-kind KIND --record PTR [--stages LIST]` (`--build-kind work` where
the ruling gave `work`; with no kind owed and none given, both as before).

The line, last in the block (`Ruled.goes_in_at`):

- `goes in at: normal (kind work, the round's kind); say another level to change it`
- below: `goes in at: priority, and critical once Q1 is answered yes (kind red-main, the round's kind); say another level to change it`
- target-red, a kind with `needs_target_red`: `goes in at: priority, and critical once Q1 is answered yes or while its target reads red (kind red-main, the round's kind); say another level to change it` (another kind: as for below)
- reason: `goes in at: priority, and critical once Q1 is answered yes or when its commission gives a reason (kind lander, the round's kind); say another level to change it`
- wait: `goes in at: critical, once Q1 is answered yes (kind lander, the round's kind); say another level to change it`
- no question open for the level: `goes in at: priority, and critical once it has a yes (kind red-main, the round's kind); say another level to change it`
- after a no: `goes in at: priority (kind red-main, the round's kind); say another level to change it`; after a yes: `goes in at: critical (kind red-main, ...)`
- kind or level not configured: `goes in at: no level (kind work, the round's kind, or its level is no longer configured); give a kind with --build-kind KIND`

The page's and the connector's message, under the command for words on an item that is no
question (after the `TEXT names ...` line):

```text
  KIND is the kind of build the round's work is, since the round has stages not yet commissioned and no kind; leave --build-kind out once it has one. The kinds are: red-main (critical): a fix to a red target, ..., backlog (parked): backlog and design-only work; it never builds until released.
```

`_way`, a correction of a taking back of a plain ruling: `... Record that ruling with
--record PTR and --build-kind KIND, TEXT your wording, SAID the words quoted above and KIND
the kind of build the round's work is; the kinds are: red-main (critical): ...; it never
builds until released.`

## Test lines that pinned old words, and what they say now

- `test_rule.py::test_a_stage_the_round_does_not_have_is_refused`: the `run:` line is now
  `... --text TEXT [--said SAID unless PTR is comms:<digits>] --build-kind KIND --record PTR [--stages LIST]`.
- `test_rule.py::test_a_ruling_applies_to_every_stage_or_to_the_stages_it_names` and
  `::test_an_answer_counts_among_the_rounds_rulings`: the first plain ruling of each
  carries `--build-kind work`; what they assert is unchanged.
- `test_page_answers.py`: `test_the_agents_kinds_write_nothing_and_go_in_the_message[words]`
  (the command now `... --said SAID --build-kind KIND --record ...`, and the message holds
  the KIND line), `test_the_command_takes_said_only_where_no_message_carries_the_words`
  (words: `--text TEXT{said} --build-kind KIND --record {record}`; the correction's line
  unchanged), `test_marked_words_on_an_item_that_is_no_question_record_a_plain_ruling`
  (the command carries `--build-kind KIND --record`, the message the KIND line),
  `test_a_correction_of_a_taking_back_gives_no_command_and_the_pointer_to_rule_again`
  (the reason holds `--record {pointer} and --build-kind KIND` and the kinds; the command
  run carries `--build-kind KIND`), `test_with_no_comms_words_keep_the_plain_form_and_a_taking_back_none`
  (`... is comms:<digits>] --build-kind KIND --record PTR`). `run_unchanged` fills `KIND`
  with `work`.
- `test_connector_answer.py`: `test_words_on_an_item_that_is_no_question_record_a_plain_ruling`
  (command with `--build-kind KIND`, the KIND line in the message),
  `test_a_correction_of_a_taking_back_gives_the_pointer_and_no_command` (reason and
  command as on the page), `test_every_command_the_connector_prints_is_taken_and_the_rest_say_why`
  (unchanged: `_run_unchanged` fills `KIND` with `work`).

No test was taken out, loosened or skipped; the claims of the tests above are the same,
with the command they run now naming the kind the round owes.

## Other printed `moxi rounds rule` lines

Searched every `moxi rounds rule` line in the package's source, skill and README, and in
the other packages' source: every other one names an ITEM (`revoke:`, `kind:`, `unafter:`,
`flow:`, `credit:`, a decision's or switch's id, a question) or `--supersedes`, and keeps
working. The two named by the text are left: `_form` (unknown ITEM) and `_plain` (missing
sentence) name flags, not a whole command, before the log is read. `web/src/tray.ts`'s
`leadCommand` is left as the text says. The page's `KEPT` receipt (comms not installed)
gives `command(draft, held, answering.PTR)` as its `fix`, which now carries
`--build-kind KIND` in a round that owes a kind; its reason does not list the kinds (the
text asked for them in the message only).

## Tests added, what each proves, and its failing line at the start commit

Run against the start commit's source with these test files (src, README and CHANGELOG
stashed): 85 failed, 460 passed; every new test below fails there. Line numbers are those
of the committed files.

test_rule_kind.py (fixture `round_log`: B1 declared, not commissioned):

- `test_a_plain_ruling_with_no_kind_is_refused_and_its_command_is_taken`: exit 3, log
  unchanged, the refusal's exact lines (every shipped kind with its level and doc, and the
  command); that command with TEXT, SAID, KIND and PTR filled in is taken and prints the
  line last; the next plain ruling with no flag is taken. Fails at :374 (`owes`:
  `level_asks` has no `owes_kind`).
- `test_every_command_of_the_refusal_names_the_kind`: a missing pointer beside the kind,
  then an unknown stage beside it: every `run:` line carries `--build-kind KIND --record
  PTR`; with `--build-kind work`, the stage's line carries `--build-kind work`; with a kind
  on record, the stage's line is today's, byte for byte. Fails at :411 (`assert 1 == 2`:
  one command, no kind refusal).
- `test_a_python_call_and_an_answer_are_never_refused_for_want_of_a_kind`: a plain
  `ruling.rule` call, then answers by `--text`, `--chose` and `--answered-by` by the
  command line, in a round that owes a kind; no line (no kind). Fails at :374.
- `test_no_ruling_but_a_plain_one_is_refused_for_want_of_a_kind` (6 cases): skip, park,
  `kind:`, `--standing`, `--supersedes C1`, `revoke:` taken with no kind. Fails at :374.
- `test_a_decision_is_ruled_with_no_kind_in_a_round_whose_other_stage_is_built` (the
  page kit: B1 built with decision B1.M1, B2 declared): `B1.M1=accept` taken. Fails at
  :474 (`owes_kind`).
- `test_which_rounds_owe_a_kind` (5 cases): open, finished, left the plan: not refused and
  no line; dropped, parked by a mark: refused, and the line once a kind is given. Fails at
  :374.
- `test_a_round_with_no_stage_or_a_child_rounds_stage_owes_none`: no stage, then a child
  round's stage: taken, no line. Fails at :374.
- `test_an_ended_round_refuses_with_todays_words_alone_and_takes_a_correction`: one unmet,
  the ended round's, no `KIND`; `--supersedes` taken. Fails at :374.
- `test_a_kind_taken_back_is_owed_again`. Fails at :546 (`assert 0 == 3`).
- `test_a_kind_no_longer_configured_still_stands_and_the_line_says_so`: not refused, the
  `no level` line. Fails at :556.
- `test_the_line_ends_the_block_of_a_plain_ruling_a_correction_and_an_answer`: the line
  after `_kind_lines` for the ruling that gives the kind, last for a later plain ruling, a
  correction and an answer; `Ruled.goes_in_at` from Python too. Fails at :569.
- `test_no_line_for_a_skip_a_decision_or_a_switch`: skip, switch, `kind:` and a standing
  ruling print none. Fails at :597 (`goes_in_at` missing).
- `test_a_decision_prints_no_line` (kit): a plain ruling prints the line, the decision
  none. Fails at :608 (no line printed).
- `test_the_line_of_a_level_that_asks_says_both_levels` (5 cases: below, target-red with
  red-main and with lander, reason, wait). Fails at :637 (`goes_in_at` missing).
- `test_with_no_question_open_the_line_waits_for_a_yes` (withdrawn, parked). Fails at
  :644.
- `test_a_yes_and_a_no_give_the_line_the_level_answered`. Fails at :652.
- `test_an_open_hurry_question_keeps_the_kinds_level_until_it_is_answered`. Fails at :662.
- `test_the_refusal_and_the_line_with_other_names`: levels urgent/soon/usual/shelved and
  kinds hotfix/chore: the refusal lists them, the line names them. Fails at :680
  (`assert 0 == 3`).

test_commission_kind.py (git repo, merge queue configured):

- `test_a_kind_that_does_not_ask_goes_in_at_the_level_the_line_says`: work; the
  commission's event level equals the line's. Fails at :514.
- `test_a_kind_that_asks_goes_in_where_the_line_says_before_and_after_the_answer` (no
  answer, yes, no). Fails at :530.
- `test_each_unanswered_value_reads_in_the_line_as_the_commission_places_it` (below;
  target-red with red-main, target red, which takes critical at once, and with lander,
  which takes priority; reason without a reason, priority, and with one, critical).
  Fails at :551.
- `test_under_wait_the_line_says_the_level_waits_and_the_commission_is_refused`: refused
  as today; after a yes, the commission's critical equals the answer's line. Fails at
  :565.

test_page_answers.py (kit, B2 not commissioned):

- `test_a_pick_and_an_answer_by_a_ruling_are_recorded_in_a_round_that_owes_a_kind`
  (`pageacts.send`, a pick and an answered-by). Fails at :464 (`owes_kind`).
- `test_in_a_round_with_a_kind_words_and_a_taking_back_keep_the_plain_form`: commands and
  the way out as today, no `KIND` in the message, the command taken. Fails at :262
  (`pageacts.KIND`, in `run_unchanged`).

test_connector_answer.py:

- `test_answers_through_the_connector_are_taken_in_a_round_that_owes_a_kind` (a pick, and
  the answered-by command run). Fails at :798 (`owes_kind`).
- `test_words_in_a_round_with_a_kind_keep_the_plain_form`. Fails at :328
  (`pageacts.KIND`, in `_run_unchanged`).

test_corrections.py:

- `test_the_way_out_from_a_taking_back_of_a_plain_ruling_names_the_kind_owed`: the way out
  carries `--build-kind KIND`, the filled command is taken, and with a kind on record the
  way out is today's. Fails at :607 (`owes_kind`).

Changed tests that are now red at the start for this work's words: those listed under
"Test lines that pinned old words". Tests whose claim changed: none; the ones there run a
command that now names the kind the round owes.

No test added waits on time, a process or a socket, so none was run five times.

Test files added to or changed, for Windows and macOS: `packages/rounds/tests/test_rule_kind.py`,
`test_rule.py`, `test_page_answers.py`, `test_connector_answer.py`, `test_corrections.py`,
`test_commission_kind.py`.

## Suites run

All runs as an ordinary user, umask 022, `uv run --locked --all-packages pytest -q -n 4`,
from packages/rounds, CPython 3.12.13.

- The whole of packages/rounds, in 25 parts of 10 files each: 11,602 passed, 1 failed,
  5 skipped; wall 1,792 s. The failure was mine:
  `test_kind_guards.py::test_only_the_commands_that_set_a_kind_import_the_guards`
  (pageacts imported `kind_guards`); fixed by `ruling.kinds_owed`.
- After the fix, the three parts that ran its files or pageacts' (parts 10, 13 and 14,
  `test_hand_in.py` to `test_landed.py`, `test_need_reads.py` to `test_page.py`,
  `test_page_acts.py` to `test_precheck_owed.py`): 1,159 passed, 2 skipped, 141 s.
- The touched files with test_hand_in, test_kind_guards, test_skill and test_keep_sorted:
  624 passed, 92 s; then test_rule_kind, test_kind_guards and test_skill after the last
  test edit: 119 passed, 18 s.
- Total for the package at the build commit: 11,603 passed, 0 failed, 5 skipped. The
  skips: `test_open_builds.py:174` and `:191` (need ssh-keygen, not installed here),
  `test_check_slots.py:1026`, `test_sweep.py:418`, `test_watched_paths.py:158` (Windows
  only). No browser test failed or errored here.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times, reads, starts pass), 272 s.
- `uv run --locked moxi-dev check --only lint`: sync pass, lint pass, exit 0.

## The proof of the whole

`proof.sh`, outside the repo: a temporary folder holding HOME, MOXI_HOME and every XDG
folder (config, state, cache, data, runtime); no comms configured; `https://` pointers;
a git repo of its own, a project `demo` landing through its queue, the round
`demo/search` in the fix flow with B1 and B2 declared. Each ruling is the command itself
(`moxi rounds rule ...`), printed unshortened; the lander's red read before the
commission is written with one `queue_file.append` call. The folder was removed by name
afterwards. The sandbox's host name in the commission's last line is written HOST.

```text
temporary folder: /tmp/ulproof.9XNZdF
not asked: publishing asks: Keep this repo's history publishable (clean commit messages, no private text)? (suggested: yes); to set it later: moxi publishing clean-history enable /tmp/ulproof.9XNZdF/repo
not asked: publishing asks: Ask for approval before agents push to some branches? (suggested: no); to set it later: moxi publishing approval enable /tmp/ulproof.9XNZdF/repo --branch PATTERN
rounds config: /tmp/ulproof.9XNZdF/moxi/config/rounds/config.toml

== 1. a plain ruling, no kind: refused

$ moxi rounds rule demo/search --text Search reads the live notes only. --said Asked: "Archived too?" Said: "Live ones only." --record https://example.com/said/1 --as lead
moxi rounds rule: refused, with nothing written:
  - demo/search has stages not yet commissioned and no kind for its work; the kinds are: red-main (critical): a fix to a red target, lander (critical): a fix to the lander or the merge queue, ruled (priority): work in a round the operator ruled a priority round, unblocks (priority): work that unblocks urgent work, work (normal): anything else, low (low): work that can wait behind every normal build, backlog (parked): backlog and design-only work; it never builds until released
    run: moxi rounds rule demo/search --text TEXT [--said SAID unless PTR is comms:<digits>] --build-kind KIND --record PTR
[exit 3]

== 2. an answer while the round has no kind: accepted

$ moxi rounds ask demo/search Should search show the note's date? --from https://example.com/said/1 --option a=Yes, the date --option b=No date --as lead
Q1: Should search show the note's date?
blocks: all   from: https://example.com/said/1
a: Yes, the date
b: No date
[exit 0]

$ moxi rounds rule demo/search Q1 --chose a --record https://example.com/said/2 --as lead
Recorded as C1: Yes, the date
answers Q1: Should search show the note's date?
chose a: Yes, the date
tags: none
[exit 0]

== 3. the refused command again, with --build-kind work

$ moxi rounds rule demo/search --text Search reads the live notes only. --said Asked: "Archived too?" Said: "Live ones only." --build-kind work --record https://example.com/said/1 --as lead
Recorded as C2: Search reads the live notes only.
said (typed): Asked: "Archived too?" Said: "Live ones only."
tags: none
demo/search's work: kind work (given by C2), level normal
goes in at: normal (kind work, the round's kind); say another level to change it
[exit 0]

== 4. a later plain ruling, no flag

$ moxi rounds rule demo/search --text Search ignores drafts. --said Said: "Leave drafts out." --record https://example.com/said/2 --as lead
Recorded as C3: Search ignores drafts.
said (typed): Said: "Leave drafts out."
tags: none
goes in at: normal (kind work, the round's kind); say another level to change it
[exit 0]

== 5. --build-kind red-main and its question

$ moxi rounds rule demo/search --text Search is fixed first: it is red on main. --said Said: "Main is red, fix search first." --build-kind red-main --record https://example.com/said/1 --as lead
Recorded as C4: Search is fixed first: it is red on main.
said (typed): Said: "Main is red, fix search first."
tags: none
demo/search's work: kind red-main (given by C4), level critical
asked the operator as Q2
goes in at: priority, and critical once Q2 is answered yes (kind red-main, the round's kind); say another level to change it
[exit 0]

== 6. the question answered a

$ moxi rounds rule demo/search Q2 --chose a --record https://example.com/said/2 --as lead
Recorded as C5: Yes: run it critical; every other batch's CI waits for it
answers Q2: Should demo/search run critical work (kind red-main)? Every other batch's CI waits for each critical build, and a yes holds for every stage of demo/search at critical (no recommendation: only you can weigh this work against holding every other batch's CI).
chose a: Yes: run it critical; every other batch's CI waits for it
tags: urgency, level-ask, kind:permission
demo/search's work: kind red-main (given by C4), level critical, agreed by C5
goes in at: critical (kind red-main, the round's kind); say another level to change it
[exit 0]

== 7. the question answered b, in place of a

$ moxi rounds rule demo/search Q2 --chose b --supersedes C5 --record https://example.com/said/2 --as lead
Recorded as C6: No: give it priority
answers Q2: Should demo/search run critical work (kind red-main)? Every other batch's CI waits for each critical build, and a yes holds for every stage of demo/search at critical (no recommendation: only you can weigh this work against holding every other batch's CI).
chose b: No: give it priority
tags: urgency, level-ask, kind:permission
demo/search's work: kind red-main (given by C4), level priority, agreed by C6
goes in at: priority (kind red-main, the round's kind); say another level to change it
[exit 0]

== 8. a correction of a plain ruling

$ moxi rounds rule demo/search --text Search ignores drafts and templates. --said Said: "Templates too." --supersedes C3 --record https://example.com/said/1 --as lead
Recorded as C7: Search ignores drafts and templates.
said (typed): Said: "Templates too."
tags: none
goes in at: priority (kind red-main, the round's kind); say another level to change it
[exit 0]

== 9. commission B1 with the round's kind

$ moxi rounds commission demo/search B1 --builder coder --kind red-main --as lead
[the block's header line, naming the round, its stage B1 and its flow, is left out: the public scan reads it as a pointer]
repo demo   branch work-b1   base 095b7b3   target main
level: priority, kind red-main, rank 0
worktree /tmp/ulproof.9XNZdF/moxi/data/rounds/worktrees/demo/work-b1
scratch  /tmp/ulproof.9XNZdF/moxi/cache/rounds/scratch/demo/work-b1/d730aa527a184799
         (logs and probes only: rounds removes it when the build ends; never remove it yourself)
you run four commands, from the worktree: moxi rounds claim (first), moxi rounds next, moxi rounds check, moxi rounds finish
a question for the operator: tell your lead
a setting you add that is off by default, or a step the work needs after landing before it runs as built, is a switch: record it when you add it, moxi rounds switch demo/search (--key MODULE:KEY | --what TEXT) --how TEXT --needs lead|operator --stage B1
finish: merge into main, by builder, after its verification is recorded publishable by the checker and the check passes at the tip.
        You do not record a verdict or mark a finding.
reads: nothing named
rulings this build follows:
  C1  Yes, the date (https://example.com/said/2)
      answers Q1: Should search show the note's date?
      chose a: Yes, the date
  C2  Search reads the live notes only. (https://example.com/said/1)
      said (typed): Asked: "Archived too?" Said: "Live ones only."
  C4  Search is fixed first: it is red on main. (https://example.com/said/1)
      said (typed): Said: "Main is red, fix search first."
  C7  Search ignores drafts and templates. (https://example.com/said/1)
      said (typed): Said: "Templates too."
slices: none
skipped by the operator: none
agreed: C6; the round's kind red-main, agreed by C6

commissioned for coder   build d730aa527a184799   host HOST
[exit 0]

== the commission's level line beside the last 'goes in at' line
level: priority, kind red-main, rank 0
goes in at: priority (kind red-main, the round's kind); say another level to change it

left in place, for removal by name: /tmp/ulproof.9XNZdF
```

The commission's `level: priority, kind red-main, rank 0` matches the last
`goes in at: priority (kind red-main, the round's kind); ...` (printed for the correction
in step 8, after the no in step 7).

## The scan

See the end of this report.

## Choices (where the text left one)

- **The line's level for a stage with a level line of its own** (minor, forecloses
  nothing). `goes_in_at` follows `kind_placed` for a build with no level on record:
  it does not read a dropped build's old level line (`placed`'s "keeps" branch and its
  "already at that level" branch). A stage commissioned again after a drop could, in that
  corner, take a level the line does not name. Reading per stage would need a stage to
  name, and the line is the round's.
- **Where the refusal sits among the gates** (minor): after the form's gates, so a
  refusal lists the pointer, then an unknown stage, then the kind.
- **Settings with no kinds** (minor): a `kinds` key missing or empty, or no settings,
  hold the gate (`ruling._configures_kinds`); the page's list reads the same way.
- **`--supersedes` beside a plain ruling** is never refused (the text's list), even in
  a round that owes a kind; it gets the line when a kind stands.
- **The page's list of kinds** comes through `ruling.kinds_owed` rather than
  `kind_guards` in pageacts, to keep the set a test pins (see "Not foreseen").
- **The skill's word for the person**: "Writing a ruling" says "the operator"
  throughout, so the bullet reads `Show the operator the ruling as printed, with the
  level the work goes in at.` The body is now 1,700 words by the skill test's count
  (the limit); `test_skill.py` passes.
- **README placement**: the refusal and the line went in a paragraph **A kind owed.**
  right after **The round's kind.**, inside "Urgency levels and kinds".
- **The proof's stage**: the fix flow declares a stage only as `commission` commissions
  it, so the proof script declares B1 and B2 with one `log.append` of `stage.declared`
  (setup, not a ruling); every ruling is the command itself.

No new restriction beyond the one asked for, and no capability lost.

## Deploy steps

None: no config key, setting, store migration or event field. Scripts that record plain
rulings with `moxi rounds rule` in rounds that have a stage not yet commissioned need
`--build-kind KIND` on the first one (the CHANGELOG says so).

## For the lead, before the local checks

- The sandbox's system Python was 3.12.3, whose argparse refuses an optional positional
  after options (`unrecognized arguments: Q1`): at the start commit 68 tests of
  `test_rule.py` failed with it. Every run here used a uv-managed CPython 3.12.13, where
  the start commit's `test_rule.py` and `test_rule_kind.py` pass (207 passed).
- `test_open_builds.py`'s two ssh-keygen tests skip here (no ssh-keygen).

## Scan output

`uv run --locked moxi publishing scan --ci --rev HEAD --from f4b6b4cc9d02f4da81f6a1efc66c66d957e61a0d .`
from the repo root, over the build commit, this report's commit and the tree.

The first run exited 3 with one hit, in this report:
the round-pointer rule matched the proof's commission block header line, at line 380, and `moxi publishing: 1 hit(s) a public repo can't hold`. That
line is now left out of the proof's output above, named in brackets. The run after it
printed nothing but uv's build lines and exited 0. The build commit itself had no hit
in either run. My own read of `git diff f4b6b4cc9d02..HEAD` finds no home path, machine
name, user name, token or key.
