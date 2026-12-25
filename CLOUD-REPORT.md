# Cloud report: the lander's notices name the level; finish takes no --urgent

effort: medium

Start commit: `832db0e6d113b061ac4a47079ebe3dd9fa1e3e75` (merge of `loadout-opencode-order`,
2026-12-25). Branch: `claude/cloud-ul-b17-level-notices`. Build commit: `a1aa633e53eb`.

Nothing of this work was in the start commit. Every point is built; no point was left as
the code had it.

## What was built, file by file (packages/rounds only)

- `src/moxi_rounds/batching.py`
  - `URGENT_NOTICES` is renamed `STAYING_NOTICES` (same seven abouts).
  - New module function `staying(member, facts)`: the sentence a staying notice ends
    with. Plain (`levels.plain_facts`) gives nothing; old urgent gives
    `STAYS_URGENT`; `as_set["runs"] == "never"` gives the release by `mark`; any other
    gives `It stays <levels.words> until it lands or is dropped: queue its fix job with
    moxi launcher queue add --brief-file FILE --round R --stage B --step build, then
    finish it again.` `facts` None (round unreadable, or no open build of the stage)
    reads the member's own level, `as_set` and rank, with no kind.
  - New `_Pass.people_level(name, stage)`: `people_detail`'s three plus
    `levels.of_build` of the same `write.look` read, so the round is read once.
    `people_detail` now delegates to it (unchanged answer).
  - `tell_member` appends `staying(...)` for an about in `STAYING_NOTICES` (no longer
    keyed on `member.urgent`).
  - `tell_main`: the owner's `Land the fix with moxi rounds finish --urgent; the queue
    keeps landing ...` becomes `<fix sentence> The queue keeps landing builds that add no
    new failure meanwhile.`; the covered lead's notice now ends with the fix sentence too.
  - `director_notice`: `The fix lands with moxi rounds finish --urgent, at the front of
    the queue; the queue keeps ...` becomes `<fix sentence>` (only when the text it wraps
    doesn't already hold it) and `The queue keeps landing builds that add no new
    failure.`
  - New `_Pass.red_fix()`: `kind_guards.red_target_fix(self.settings)`, or empty.
  - `pause`: `Only urgent members land until it is resumed` becomes `Only <still_lands>
    land until it is resumed`, or `No build lands until it is resumed`.
  - Module docstring (Telling) says the three.
- `src/moxi_rounds/kind_guards.py`: new `red_target_fix(settings)`, the one function
  both red-target notices use; module docstring and `__all__` say it.
- `src/moxi_rounds/queue_view.py`: new `still_lands(queue)` (the levels of
  `queue.level_table()` that declare `lands_while_paused`, `or`-joined, plus `and those
  marked urgent before levels` while a member of `queue.queued()` is in
  `URGENT_BAND`; `builds marked urgent before levels` with no such level; None when
  nothing). The `paused:` fix line uses it; module docstring and `__all__` say it.
- `src/moxi_rounds/queue_log.py`: `STAYS_URGENT` loses `, with or without --urgent,`;
  module text says a mark stands only in a log from before levels.
- `src/moxi_rounds/cli.py`: `_refuse_urgent_over_a_level` becomes `_refuse_urgent`,
  run for every build right after the round and stage are known (given or found from
  the worktree), before `queue_repo`, `refuse_flags` or any write. `--urgent` is kept on
  the parser with `help=argparse.SUPPRESS`, out of the mutually exclusive group;
  `_queue_finish` no longer passes `urgent`. Usage line and module text drop it.
- `src/moxi_rounds/joining.py`: `refuse_flags(*, leave_, repo, name, stage)` refuses only
  `--leave`; `join` keeps `urgent` and its docstring says no command passes it; module
  text says so.
- `src/moxi_rounds/events.py`: the `queue.urgent` comment.
- `README.md`: the Joining paragraph of the merge queue (the five `finish --urgent`
  places and the stays-urgent words), the Telling paragraph (pause and red target),
  the `moxi rounds queue` paragraph, and under Urgency levels: the lander's order, what
  joins carry, the commission's level line, the self-start, and interface 11's
  `build_levels`.
- `CHANGELOG.md`: one entry at the top of `## Unreleased`.

Source files the text didn't foresee: none. Test file it didn't foresee:
`tests/test_kind_guards.py` (see below).

## Every place that named `finish --urgent`, and what it says now

| Place | Now |
|---|---|
| batching.py `tell_main` (owner) | `Commission the fix with --kind red-main (critical), or give it to a build that is open: moxi rounds mark ROUND B<n> --kind red-main --reason TEXT. The queue keeps landing builds that add no new failure meanwhile.` |
| batching.py `director_notice` | the same fix sentence (once), then `The queue keeps landing builds that add no new failure.` |
| queue_log.py `STAYS_URGENT` (`with or without --urgent`) | `it stays urgent: its next finish joins the queue urgent until it lands or is dropped; queue its fix job with moxi launcher queue add --urgent` |
| queue_log.py module text | `A queue.urgent (URGENT) line marks the build urgent ... Such a mark stands only in a log from before levels: no command writes one now, and nothing rewrites one that stands.` |
| cli.py usage `[--again ID \| --urgent \| --leave]` | `[--again ID \| --leave]` |
| cli.py module text (`--urgent` marks the build urgent ...) | `A build's level says how urgent it is, and it changes by mark: --urgent is refused for every build ...` |
| cli.py `--urgent` help | suppressed |
| cli.py `_refuse_urgent_over_a_level` docstring | `_refuse_urgent`: "Refuse `finish --urgent`, for every build: ..." (the refusal itself) |
| joining.py module text and `refuse_flags` | `No command passes it: finish refuses --urgent ...`; `refuse_flags` names only `--leave` |
| events.py `queue.urgent` comment | `... by a finish --urgent from before levels: such a mark stands only in a log from before levels, since finish refuses the flag.` (the comment on old marks) |
| README Joining paragraph (4 places) | `finish takes no --urgent, for any build ...`; one sentence keeps the words: `An urgent mark ... stands only in a log from before levels, made there by finish --urgent, and nothing rewrites one.` (the README's word on old marks) |
| README lander's order | `A member marked urgent before levels with no level on record is old urgent` |
| README what joins carry | `... with urgent false, and a finish again ...` |
| README commission's level line | `... so its level changes by mark.` |
| README self-start | `... has a level on record too, and mark --level changes it.` |
| README interface 11 | `for an open build marked urgent before levels and with no level on record` |

The CHANGELOG's older entries keep their words (history; CONTRIBUTING forbids changing
lines one didn't add).

## Each notice's text before and after

The proof below prints them all in full. In short:

- Ejected/left/held/diagnosis/halved/confirmation/blocker, plain build: unchanged.
- Same, a level with a rank: before nothing; after `It stays critical (kind red-main,
  rank 2) until it lands or is dropped: queue its fix job with moxi launcher queue add
  --brief-file FILE --round R --stage B --step build, then finish it again.`
- Same, old urgent: before `It stays urgent: its next finish joins the queue urgent,
  with or without --urgent, until ...`; after the same without `, with or without
  --urgent,`.
- Same, parked in its batch: before nothing; after `It is parked (kind backlog):
  nothing builds its fix until a lead releases it with moxi rounds mark R B --level
  LEVEL --reason TEXT.`
- Landing: unchanged, never a sentence.
- Red target, owner: `Land the fix with moxi rounds finish --urgent; the queue ...`
  becomes the fix sentence and `The queue keeps landing ... meanwhile.`
- Red target, covered lead: gains the fix sentence at its end.
- Red target, director: `The fix lands with moxi rounds finish --urgent, at the front of
  the queue; the queue ...` becomes the fix sentence (where the owner's text didn't
  already carry it) and `The queue keeps landing builds that add no new failure.`
- Pause, director: `Only urgent members land until it is resumed` becomes `Only builds at
  critical land ...`, `Only builds at critical and those marked urgent before levels
  land ...`, `Only builds marked urgent before levels land ...` or `No build lands ...`.
- Pause, queue view: `; urgent members still land meanwhile` becomes `; <same words>
  still land meanwhile`, or nothing after `dealt with`.
- `finish --urgent`, plain build in a queue repo: before it joined and marked the build
  urgent; after refused, exit 3: `finish takes no --urgent: a build's level says how
  urgent it is, and it changes by mark` / `run: moxi rounds mark R B --level LEVEL
  --reason TEXT`. With a level: unchanged (`B2 has a level on record (priority); a level
  changes by mark`). Old urgent: before it joined; after `B2 is marked urgent already,
  and stays so until it lands or is dropped: finish it with no flag` / `run: moxi rounds
  finish R B`. No queue repo: before BadArgument (exit 2) `--urgent is for a build in a
  repo that lands through its queue ...`; after the plain refusal (exit 3).

## Tests

Added: `tests/test_level_notices.py` (87 tests).

| Test | Proves | Red at the start commit (failing line) |
|---|---|---|
| `test_each_member_notice_ends_with_the_level_its_build_stays_at` (7 abouts x 8 builds) | the sentence for plain, a plain level with a kind, a level with a rank, old urgent, parked, other names, a "plain-sounding" name declared never, an "urgent-sounding" name declared plain; recipients and key unchanged | line 108 (`tell_member` stand-in: batching.py:6471 reads `people_detail`, no level read) |
| `test_the_seven_notices_and_no_landing_say_it` | the seven abouts; a landing gets none | line 115, `batching.STAYING_NOTICES` missing |
| `test_a_build_whose_round_cant_be_read_keeps_its_level_without_its_kind_and_is_told` | level and rank kept, kind gone, notice still handed to the teller | line 124 (batching.py:6471) |
| `test_the_round_says_the_level_over_the_members_own` | the round's level wins over the queue file's | line 140 (batching.py:6471) |
| `test_the_fix_jobs_line_filled_in_is_one_the_launchers_parser_takes` | the printed `queue add` line, FILE filled in, parses with `moxi_launcher.cli.build_parser()`: action add, `--brief-file`, `--round`, `--stage`, `--step`; no `--urgent`, no `--level` | line 146, `batching.staying` missing |
| `test_an_ejected_member_with_a_level_is_told_it_in_a_lander_pass` | one real lander pass: an ejection's notice to the lead ends with `It stays low (kind low, rank 2) ...` | line 168 (`endswith`) |
| `test_the_red_targets_fix_names_the_kinds_by_what_they_declare` (4) | one/two `needs_target_red` kinds in config order, none (runs alone), none alone (first level), all under other names | line 206, `kind_guards.red_target_fix` missing |
| `test_the_red_targets_fix_of_the_shipped_kinds_and_of_none` | shipped kinds; no kinds gives None | line 211, same |
| `test_a_red_target_tells_its_owner_and_a_covered_lead_the_kinds_of_the_fix` | real passes: owner and covered lead each carry the sentence once; no notice names `finish --urgent` | line 246 |
| `test_a_red_target_with_no_owner_session_tells_the_director_the_kinds_once` | director's notice carries it once | line 260 |
| `test_a_red_target_names_two_kinds_of_other_names_in_the_configs_order` | config `[kinds]` with two `needs_target_red` kinds | line 273 |
| `test_a_red_target_with_no_kind_that_needs_it_names_the_kinds_that_run_alone` | none declares it: the alone level's kind | line 279 |
| `test_the_red_targets_mark_line_filled_in_is_taken_while_the_target_reads_red` | the `mark` line read from the owner's real notice, filled in, exits 0 and records `kind red-main` while main reads red | line 289 (no `mark` line in the start's notice) |
| `test_what_still_lands_while_paused_is_read_from_what_the_levels_declare` (6) | one, two, none lands-while-paused level, each with and without an old urgent member, other names; the view line | line 324, `queue_view.still_lands` missing |
| `test_the_pauses_notice_and_the_queues_line_say_the_same` (4) | real passes pausing the queue (shipped levels and a config with none): director's text and view line say the same words | line 355 (`Only urgent members land`) |
| `test_finish_urgent_is_refused_for_a_plain_build_writing_nothing` | exit 3, words, queue file and round log unchanged, the `run:` line filled in exits 0 | line 396 via `refused`, exit 0 (it joined) |
| `test_finish_urgent_is_refused_for_a_build_with_a_level` | today's refusal kept, nothing written, `run:` line accepted | green at the start: today's refusal, kept |
| `test_finish_urgent_is_refused_for_an_old_urgent_build_and_a_plain_finish_joins_urgent` | refused (also beside `--leave`), nothing written; `moxi rounds finish R B1` joins urgent with today's words | line 420 via `refused` |
| `test_finish_urgent_is_refused_where_the_repo_lands_by_finish` | refusal in a repo that lands by finish, nothing written, `run:` accepted | line 438 via `refused`, exit 2 |
| `test_finish_keeps_urgent_out_of_its_usage_and_help` | help has `--leave`, no `--urgent` | line 449 (`--urgent` in usage) |
| `test_no_text_of_the_package_tells_anyone_to_run_finish_urgent` | only the refusal's docstring, the `queue.urgent` comment and the README's sentence on old marks hold `finish --urgent` (src `.py`, `.toml`, README) | line 467 (README, cli, queue_log hits) |

Changed (claim changed where noted):

- `test_queue_telling.py`: `STAYS` loses `, with or without --urgent,`. Same claim.
- `test_queue_main.py`: two asserts on `finish --urgent` now assert the red-main fix
  sentence. Claim changed: the red notice names the fix's kind, not the flag.
- `test_queue_join.py`: `test_urgent_and_leave_are_refused_where_the_repo_lands_by_finish`
  is now `test_leave_is_refused_where_the_repo_lands_by_finish` (`refuse_flags` lost
  `urgent`; the urgent refusal in such a repo is in the new file). In
  `test_a_build_finished_urgent_and_given_a_level_joins_plain_again` the old mark is
  made by `joining.join(..., urgent=True)` instead of `finish --urgent` through `main`.
- `test_level_mark.py`: four finishes through `main` with `--urgent` make the old mark by
  `joining.join(ROUND, "B1", by="fixer", urgent=True)`; same claims. Today's refusal
  test is unchanged and passes.
- `test_kind_guards.py`: `test_only_the_commands_that_set_a_kind_import_the_guards` pins
  the modules naming `kind_guards`; batching.py now names it for the wording function.
  The list gains `batching.py`, and a new assert holds that batching uses
  `kind_guards.red_target_fix` and nothing else, so the claim (no other module runs
  a guard) is still proved.
- `test_queue_batch.py` and `test_queue_view_levels.py` needed no change: their asserts
  (`It stays urgent`, `moxi launcher queue add --urgent`, `STAYS_URGENT` lines) still
  hold; the view tests don't pin the paused line.

Files to run on Windows and macOS: `tests/test_level_notices.py`,
`tests/test_kind_guards.py`, `tests/test_level_mark.py`, `tests/test_queue_join.py`,
`tests/test_queue_main.py`, `tests/test_queue_telling.py`.

## Runs

All with `uv run --locked --all-packages pytest`, UV_PYTHON=3.12, as an ordinary user,
umask 022.

- Touched files before the change: 399 passed (115 s).
- Touched files plus the new file and test_kind_guards, at the end: 525 passed (120 s).
- New file at the start commit (src and README of the start commit, the file copied
  with `STAYING_NOTICES` written as a literal so it collects): 86 failed, 1 passed; the
  one green there is the refusal for a build with a level, which stands today.
- Whole suite of packages/rounds, 22 parts of 12 files each, -n 4: 11825 passed, 5
  skipped, 69 failed, wall 1198 s.
  - 68 failed in `tests/test_rule.py` (`moxi rounds: error: unrecognized arguments: Q1`
    from argparse): the same 68 fail at the start commit (68 failed, 102 passed there),
    so they are this sandbox's (its Python 3.12's argparse with that parser), not this
    work's.
  - 1 failed in `tests/test_kind_guards.py` (the pinned list above), fixed after; that
    file then ran 39 passed.
  - Skips: 5, the suite's own conditions (none are browser tests).
- Timing: the new file uses fake CI and a fake clock and waits on nothing; it was run five
  times under -n 2 all the same: 87 passed each time (9.6 s, 10.1 s, 9.7 s, 9.8 s, 9.7 s).
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns,
  machine, times, reads, starts pass). A first run flagged the test's example round name
  after `--round` as a pointer to a round; the tests use `proj1/search`.
- `moxi-dev check --only lint`: exit 1, only deptry's known `_wmi` finding in
  packages/moxi-dev/tests/test_kit.py; rounds' contracts (3 kept) and deptry pass.

## Choices

1. Red target, covered lead (minor): section 2 names two places, but the done-when tests
   the notice to a covered lead too, so the covered lead's notice also ends with the fix
   sentence. Forecloses nothing.
2. Director's notice (minor): it wraps the owner's text, which now carries the fix
   sentence; the sentence is appended again only when that text doesn't hold it (a red
   run whose failures differ), so the director reads it once. The trailing `The queue
   keeps landing builds that add no new failure.` stays as today.
3. Fallback kinds (minor): "the kinds of the level that comes first in order" is read as
   the first level in order that some kind gives (the first level itself may have none).
4. A member whose round is read but holds no open build of the stage (minor): read like
   an unreadable round, the member's own level and rank, which keeps today's stays-urgent
   sentence for such an old urgent member.
5. "A member that waits in the old urgent place" (minor): any member of `queue.queued()`
   (waiting or in a running batch) in `URGENT_BAND`, so a level that keeps the urgent
   place counts, as `take_batched` and `_takes_now` take it while paused.
6. The parked sentence uses `levels.words` with its rank, as every other.
7. `--urgent` left the mutually exclusive group with `--leave` (minor): with both given,
   the refusal (exit 3) is seen, not argparse's exit 2.
8. The refusal runs before `queue_repo` and `refuse_flags`, so in a repo that lands by
   finish `--urgent` gets the same refusal (exit 3) where it had a BadArgument (exit 2).
9. The round in the new tests is `proj1/search`, not the text's example: the tags step
   (and the scan) read the example's name after `--round` as a pointer to a round.

## Deploy

None: no config key, setting, store or interface number changes. Logs that hold an old
`queue.urgent` read as before.

## For the lead

- `test_rule.py`'s 68 failures are at the start commit too in this sandbox.
- Lint's only failure is the known `_wmi` one.

## The proof: every notice, before and after

`proof.py`, kept outside the repo, run with `uv run --locked --all-packages python -I`
from packages/rounds, once with the start commit's `src` in place and once at the build.
HOME, MOXI_HOME and each XDG folder are a new temporary folder; it writes only the two
throwaway queue files of the pause there, and starts no lander, launcher or comms.

### Before (start commit)

```text
== before: home notices-home-serj6ixl (a temporary folder)

-- a member's notice (each of the seven, then a landing)
[plain / ejected] proj1/search B2 was ejected from proj-a's queue: the scan refused.
[plain / left] proj1/search B2 left proj-a's queue: moved.
[plain / held] proj1/search B2 is held aside in proj-a's queue: comparison did not prove the failure new.
[plain / diagnosis] proj1/search B2 is in batch abc-1, which is red: it is the suspect.
[plain / halved] proj1/search B2 is in a half of batch abc-1, which is red.
[plain / confirmation] proj1/search B2 is being confirmed alone after batch abc-1 was red.
[plain / blocker] proj1/search B2 was ejected from proj-a's queue for a conflict with proj1/other B1, which landed. Next: finish again.
[plain / landed] proj1/search B2 landed.
[critical, kind red-main, rank 2 / ejected] proj1/search B2 was ejected from proj-a's queue: the scan refused.
[critical, kind red-main, rank 2 / left] proj1/search B2 left proj-a's queue: moved.
[critical, kind red-main, rank 2 / held] proj1/search B2 is held aside in proj-a's queue: comparison did not prove the failure new.
[critical, kind red-main, rank 2 / diagnosis] proj1/search B2 is in batch abc-1, which is red: it is the suspect.
[critical, kind red-main, rank 2 / halved] proj1/search B2 is in a half of batch abc-1, which is red.
[critical, kind red-main, rank 2 / confirmation] proj1/search B2 is being confirmed alone after batch abc-1 was red.
[critical, kind red-main, rank 2 / blocker] proj1/search B2 was ejected from proj-a's queue for a conflict with proj1/other B1, which landed. Next: finish again.
[critical, kind red-main, rank 2 / landed] proj1/search B2 landed.
[old urgent / ejected] proj1/search B2 was ejected from proj-a's queue: the scan refused. It stays urgent: its next finish joins the queue urgent, with or without --urgent, until it lands or is dropped; queue its fix job with moxi launcher queue add --urgent.
[old urgent / left] proj1/search B2 left proj-a's queue: moved. It stays urgent: its next finish joins the queue urgent, with or without --urgent, until it lands or is dropped; queue its fix job with moxi launcher queue add --urgent.
[old urgent / held] proj1/search B2 is held aside in proj-a's queue: comparison did not prove the failure new. It stays urgent: its next finish joins the queue urgent, with or without --urgent, until it lands or is dropped; queue its fix job with moxi launcher queue add --urgent.
[old urgent / diagnosis] proj1/search B2 is in batch abc-1, which is red: it is the suspect. It stays urgent: its next finish joins the queue urgent, with or without --urgent, until it lands or is dropped; queue its fix job with moxi launcher queue add --urgent.
[old urgent / halved] proj1/search B2 is in a half of batch abc-1, which is red. It stays urgent: its next finish joins the queue urgent, with or without --urgent, until it lands or is dropped; queue its fix job with moxi launcher queue add --urgent.
[old urgent / confirmation] proj1/search B2 is being confirmed alone after batch abc-1 was red. It stays urgent: its next finish joins the queue urgent, with or without --urgent, until it lands or is dropped; queue its fix job with moxi launcher queue add --urgent.
[old urgent / blocker] proj1/search B2 was ejected from proj-a's queue for a conflict with proj1/other B1, which landed. Next: finish again. It stays urgent: its next finish joins the queue urgent, with or without --urgent, until it lands or is dropped; queue its fix job with moxi launcher queue add --urgent.
[old urgent / landed] proj1/search B2 landed.
[parked in its batch / ejected] proj1/search B2 was ejected from proj-a's queue: the scan refused.
[parked in its batch / left] proj1/search B2 left proj-a's queue: moved.
[parked in its batch / held] proj1/search B2 is held aside in proj-a's queue: comparison did not prove the failure new.
[parked in its batch / diagnosis] proj1/search B2 is in batch abc-1, which is red: it is the suspect.
[parked in its batch / halved] proj1/search B2 is in a half of batch abc-1, which is red.
[parked in its batch / confirmation] proj1/search B2 is being confirmed alone after batch abc-1 was red.
[parked in its batch / blocker] proj1/search B2 was ejected from proj-a's queue for a conflict with proj1/other B1, which landed. Next: finish again.
[parked in its batch / landed] proj1/search B2 landed.
[round unreadable, critical rank 2 / ejected] proj1/search B2 was ejected from proj-a's queue: the scan refused.
[round unreadable, critical rank 2 / left] proj1/search B2 left proj-a's queue: moved.
[round unreadable, critical rank 2 / held] proj1/search B2 is held aside in proj-a's queue: comparison did not prove the failure new.
[round unreadable, critical rank 2 / diagnosis] proj1/search B2 is in batch abc-1, which is red: it is the suspect.
[round unreadable, critical rank 2 / halved] proj1/search B2 is in a half of batch abc-1, which is red.
[round unreadable, critical rank 2 / confirmation] proj1/search B2 is being confirmed alone after batch abc-1 was red.
[round unreadable, critical rank 2 / blocker] proj1/search B2 was ejected from proj-a's queue for a conflict with proj1/other B1, which landed. Next: finish again.
[round unreadable, critical rank 2 / landed] proj1/search B2 landed.

-- the red target: owner, covered lead, director
[owner] main is red at hhhhhhhhhhhh, run unknown, after its one rerun: no failure listed. The run covers: proj1/search B1 (lead lead-a), proj1/other B1 (lead lead-b). lead-a likely owns the fix, as the lead of the earliest landing it covers (proj1/search B1); if another landing it covers broke main, hand the fix to its lead. Land the fix with moxi rounds finish --urgent; the queue keeps landing builds that add no new failure meanwhile.
[covered lead] main is red at hhhhhhhhhhhh, run unknown, after its one rerun: no failure listed. It covers your landing of proj1/other B1 at mmmmmmmmmmmm. The run covers: proj1/search B1 (lead lead-a), proj1/other B1 (lead lead-b). lead-a likely owns the fix, as the lead of the earliest landing it covers (proj1/search B1); if another landing it covers broke main, hand the fix to its lead.
[director, owner offline] For the director of proj-a: main is red at hhhhhhhhhhhh, run unknown, after its one rerun: no failure listed. The run covers: proj1/search B1 (lead lead-a), proj1/other B1 (lead lead-b). lead-a likely owns the fix, as the lead of the earliest landing it covers (proj1/search B1); if another landing it covers broke main, hand the fix to its lead. Land the fix with moxi rounds finish --urgent; the queue keeps landing builds that add no new failure meanwhile. lead-a likely owns the fix, and comms reads no running session for that name (standing). Bring lead-a back (moxi launcher sessions lists its launches; moxi launcher resume SESSION_ID --brief-file FILE brings one back with this notice as its brief), or give the fix to another lead. The fix lands with moxi rounds finish --urgent, at the front of the queue; the queue keeps landing builds that add no new failure.
[director, failures differ] For the director of proj-a: main is red. The run covers: proj1/search B1 (lead lead-a), proj1/other B1 (lead lead-b). lead-a likely owns the fix, and comms reads no running session for that name (standing). Bring lead-a back (moxi launcher sessions lists its launches; moxi launcher resume SESSION_ID --brief-file FILE brings one back with this notice as its brief), or give the fix to another lead. The fix lands with moxi rounds finish --urgent, at the front of the queue; the queue keeps landing builds that add no new failure.

-- the pause: director and the queue's fix line
[director] proj-p's queue is paused: the network is down. Only urgent members land until it is resumed: moxi rounds queue --repo proj-p --resume, once that is dealt with.
[queue view]   fix: moxi rounds queue --repo proj-p --resume, once that is dealt with; urgent members still land meanwhile
[director, old urgent waiting] proj-u's queue is paused: the network is down. Only urgent members land until it is resumed: moxi rounds queue --repo proj-u --resume, once that is dealt with.
[queue view, old urgent waiting]   fix: moxi rounds queue --repo proj-u --resume, once that is dealt with; urgent members still land meanwhile

-- finish --urgent
[plain, queue repo] not refused: it joins
[level priority, queue repo] B2 has a level on record (priority); a level changes by mark
    run: moxi rounds mark proj1/search B2 --level LEVEL --reason TEXT
[old urgent, queue repo] not refused: it joins
[no queue repo] --urgent is for a build in a repo that lands through its queue, and B2 of proj1/search lands by its own finish; moxi rounds finish proj1/search B2
```

### After (build commit)

```text
== after: home notices-home-gwv2bx10 (a temporary folder)

-- a member's notice (each of the seven, then a landing)
[plain / ejected] proj1/search B2 was ejected from proj-a's queue: the scan refused.
[plain / left] proj1/search B2 left proj-a's queue: moved.
[plain / held] proj1/search B2 is held aside in proj-a's queue: comparison did not prove the failure new.
[plain / diagnosis] proj1/search B2 is in batch abc-1, which is red: it is the suspect.
[plain / halved] proj1/search B2 is in a half of batch abc-1, which is red.
[plain / confirmation] proj1/search B2 is being confirmed alone after batch abc-1 was red.
[plain / blocker] proj1/search B2 was ejected from proj-a's queue for a conflict with proj1/other B1, which landed. Next: finish again.
[plain / landed] proj1/search B2 landed.
[critical, kind red-main, rank 2 / ejected] proj1/search B2 was ejected from proj-a's queue: the scan refused. It stays critical (kind red-main, rank 2) until it lands or is dropped: queue its fix job with moxi launcher queue add --brief-file FILE --round proj1/search --stage B2 --step build, then finish it again.
[critical, kind red-main, rank 2 / left] proj1/search B2 left proj-a's queue: moved. It stays critical (kind red-main, rank 2) until it lands or is dropped: queue its fix job with moxi launcher queue add --brief-file FILE --round proj1/search --stage B2 --step build, then finish it again.
[critical, kind red-main, rank 2 / held] proj1/search B2 is held aside in proj-a's queue: comparison did not prove the failure new. It stays critical (kind red-main, rank 2) until it lands or is dropped: queue its fix job with moxi launcher queue add --brief-file FILE --round proj1/search --stage B2 --step build, then finish it again.
[critical, kind red-main, rank 2 / diagnosis] proj1/search B2 is in batch abc-1, which is red: it is the suspect. It stays critical (kind red-main, rank 2) until it lands or is dropped: queue its fix job with moxi launcher queue add --brief-file FILE --round proj1/search --stage B2 --step build, then finish it again.
[critical, kind red-main, rank 2 / halved] proj1/search B2 is in a half of batch abc-1, which is red. It stays critical (kind red-main, rank 2) until it lands or is dropped: queue its fix job with moxi launcher queue add --brief-file FILE --round proj1/search --stage B2 --step build, then finish it again.
[critical, kind red-main, rank 2 / confirmation] proj1/search B2 is being confirmed alone after batch abc-1 was red. It stays critical (kind red-main, rank 2) until it lands or is dropped: queue its fix job with moxi launcher queue add --brief-file FILE --round proj1/search --stage B2 --step build, then finish it again.
[critical, kind red-main, rank 2 / blocker] proj1/search B2 was ejected from proj-a's queue for a conflict with proj1/other B1, which landed. Next: finish again. It stays critical (kind red-main, rank 2) until it lands or is dropped: queue its fix job with moxi launcher queue add --brief-file FILE --round proj1/search --stage B2 --step build, then finish it again.
[critical, kind red-main, rank 2 / landed] proj1/search B2 landed.
[old urgent / ejected] proj1/search B2 was ejected from proj-a's queue: the scan refused. It stays urgent: its next finish joins the queue urgent until it lands or is dropped; queue its fix job with moxi launcher queue add --urgent.
[old urgent / left] proj1/search B2 left proj-a's queue: moved. It stays urgent: its next finish joins the queue urgent until it lands or is dropped; queue its fix job with moxi launcher queue add --urgent.
[old urgent / held] proj1/search B2 is held aside in proj-a's queue: comparison did not prove the failure new. It stays urgent: its next finish joins the queue urgent until it lands or is dropped; queue its fix job with moxi launcher queue add --urgent.
[old urgent / diagnosis] proj1/search B2 is in batch abc-1, which is red: it is the suspect. It stays urgent: its next finish joins the queue urgent until it lands or is dropped; queue its fix job with moxi launcher queue add --urgent.
[old urgent / halved] proj1/search B2 is in a half of batch abc-1, which is red. It stays urgent: its next finish joins the queue urgent until it lands or is dropped; queue its fix job with moxi launcher queue add --urgent.
[old urgent / confirmation] proj1/search B2 is being confirmed alone after batch abc-1 was red. It stays urgent: its next finish joins the queue urgent until it lands or is dropped; queue its fix job with moxi launcher queue add --urgent.
[old urgent / blocker] proj1/search B2 was ejected from proj-a's queue for a conflict with proj1/other B1, which landed. Next: finish again. It stays urgent: its next finish joins the queue urgent until it lands or is dropped; queue its fix job with moxi launcher queue add --urgent.
[old urgent / landed] proj1/search B2 landed.
[parked in its batch / ejected] proj1/search B2 was ejected from proj-a's queue: the scan refused. It is parked (kind backlog): nothing builds its fix until a lead releases it with moxi rounds mark proj1/search B2 --level LEVEL --reason TEXT.
[parked in its batch / left] proj1/search B2 left proj-a's queue: moved. It is parked (kind backlog): nothing builds its fix until a lead releases it with moxi rounds mark proj1/search B2 --level LEVEL --reason TEXT.
[parked in its batch / held] proj1/search B2 is held aside in proj-a's queue: comparison did not prove the failure new. It is parked (kind backlog): nothing builds its fix until a lead releases it with moxi rounds mark proj1/search B2 --level LEVEL --reason TEXT.
[parked in its batch / diagnosis] proj1/search B2 is in batch abc-1, which is red: it is the suspect. It is parked (kind backlog): nothing builds its fix until a lead releases it with moxi rounds mark proj1/search B2 --level LEVEL --reason TEXT.
[parked in its batch / halved] proj1/search B2 is in a half of batch abc-1, which is red. It is parked (kind backlog): nothing builds its fix until a lead releases it with moxi rounds mark proj1/search B2 --level LEVEL --reason TEXT.
[parked in its batch / confirmation] proj1/search B2 is being confirmed alone after batch abc-1 was red. It is parked (kind backlog): nothing builds its fix until a lead releases it with moxi rounds mark proj1/search B2 --level LEVEL --reason TEXT.
[parked in its batch / blocker] proj1/search B2 was ejected from proj-a's queue for a conflict with proj1/other B1, which landed. Next: finish again. It is parked (kind backlog): nothing builds its fix until a lead releases it with moxi rounds mark proj1/search B2 --level LEVEL --reason TEXT.
[parked in its batch / landed] proj1/search B2 landed.
[round unreadable, critical rank 2 / ejected] proj1/search B2 was ejected from proj-a's queue: the scan refused. It stays critical (rank 2) until it lands or is dropped: queue its fix job with moxi launcher queue add --brief-file FILE --round proj1/search --stage B2 --step build, then finish it again.
[round unreadable, critical rank 2 / left] proj1/search B2 left proj-a's queue: moved. It stays critical (rank 2) until it lands or is dropped: queue its fix job with moxi launcher queue add --brief-file FILE --round proj1/search --stage B2 --step build, then finish it again.
[round unreadable, critical rank 2 / held] proj1/search B2 is held aside in proj-a's queue: comparison did not prove the failure new. It stays critical (rank 2) until it lands or is dropped: queue its fix job with moxi launcher queue add --brief-file FILE --round proj1/search --stage B2 --step build, then finish it again.
[round unreadable, critical rank 2 / diagnosis] proj1/search B2 is in batch abc-1, which is red: it is the suspect. It stays critical (rank 2) until it lands or is dropped: queue its fix job with moxi launcher queue add --brief-file FILE --round proj1/search --stage B2 --step build, then finish it again.
[round unreadable, critical rank 2 / halved] proj1/search B2 is in a half of batch abc-1, which is red. It stays critical (rank 2) until it lands or is dropped: queue its fix job with moxi launcher queue add --brief-file FILE --round proj1/search --stage B2 --step build, then finish it again.
[round unreadable, critical rank 2 / confirmation] proj1/search B2 is being confirmed alone after batch abc-1 was red. It stays critical (rank 2) until it lands or is dropped: queue its fix job with moxi launcher queue add --brief-file FILE --round proj1/search --stage B2 --step build, then finish it again.
[round unreadable, critical rank 2 / blocker] proj1/search B2 was ejected from proj-a's queue for a conflict with proj1/other B1, which landed. Next: finish again. It stays critical (rank 2) until it lands or is dropped: queue its fix job with moxi launcher queue add --brief-file FILE --round proj1/search --stage B2 --step build, then finish it again.
[round unreadable, critical rank 2 / landed] proj1/search B2 landed.

-- the red target: owner, covered lead, director
[owner] main is red at hhhhhhhhhhhh, run unknown, after its one rerun: no failure listed. The run covers: proj1/search B1 (lead lead-a), proj1/other B1 (lead lead-b). lead-a likely owns the fix, as the lead of the earliest landing it covers (proj1/search B1); if another landing it covers broke main, hand the fix to its lead. Commission the fix with --kind red-main (critical), or give it to a build that is open: moxi rounds mark ROUND B<n> --kind red-main --reason TEXT. The queue keeps landing builds that add no new failure meanwhile.
[covered lead] main is red at hhhhhhhhhhhh, run unknown, after its one rerun: no failure listed. It covers your landing of proj1/other B1 at mmmmmmmmmmmm. The run covers: proj1/search B1 (lead lead-a), proj1/other B1 (lead lead-b). lead-a likely owns the fix, as the lead of the earliest landing it covers (proj1/search B1); if another landing it covers broke main, hand the fix to its lead. Commission the fix with --kind red-main (critical), or give it to a build that is open: moxi rounds mark ROUND B<n> --kind red-main --reason TEXT.
[director, owner offline] For the director of proj-a: main is red at hhhhhhhhhhhh, run unknown, after its one rerun: no failure listed. The run covers: proj1/search B1 (lead lead-a), proj1/other B1 (lead lead-b). lead-a likely owns the fix, as the lead of the earliest landing it covers (proj1/search B1); if another landing it covers broke main, hand the fix to its lead. Commission the fix with --kind red-main (critical), or give it to a build that is open: moxi rounds mark ROUND B<n> --kind red-main --reason TEXT. The queue keeps landing builds that add no new failure meanwhile. lead-a likely owns the fix, and comms reads no running session for that name (standing). Bring lead-a back (moxi launcher sessions lists its launches; moxi launcher resume SESSION_ID --brief-file FILE brings one back with this notice as its brief), or give the fix to another lead. The queue keeps landing builds that add no new failure.
[director, failures differ] For the director of proj-a: main is red. The run covers: proj1/search B1 (lead lead-a), proj1/other B1 (lead lead-b). lead-a likely owns the fix, and comms reads no running session for that name (standing). Bring lead-a back (moxi launcher sessions lists its launches; moxi launcher resume SESSION_ID --brief-file FILE brings one back with this notice as its brief), or give the fix to another lead. Commission the fix with --kind red-main (critical), or give it to a build that is open: moxi rounds mark ROUND B<n> --kind red-main --reason TEXT. The queue keeps landing builds that add no new failure.

-- the pause: director and the queue's fix line
[director] proj-p's queue is paused: the network is down. Only builds at critical land until it is resumed: moxi rounds queue --repo proj-p --resume, once that is dealt with.
[queue view]   fix: moxi rounds queue --repo proj-p --resume, once that is dealt with; builds at critical still land meanwhile
[director, old urgent waiting] proj-u's queue is paused: the network is down. Only builds at critical and those marked urgent before levels land until it is resumed: moxi rounds queue --repo proj-u --resume, once that is dealt with.
[queue view, old urgent waiting]   fix: moxi rounds queue --repo proj-u --resume, once that is dealt with; builds at critical and those marked urgent before levels still land meanwhile

-- finish --urgent
[plain, queue repo] finish takes no --urgent: a build's level says how urgent it is, and it changes by mark
    run: moxi rounds mark proj1/search B2 --level LEVEL --reason TEXT
[level priority, queue repo] B2 has a level on record (priority); a level changes by mark
    run: moxi rounds mark proj1/search B2 --level LEVEL --reason TEXT
[old urgent, queue repo] B2 is marked urgent already, and stays so until it lands or is dropped: finish it with no flag
    run: moxi rounds finish proj1/search B2
[no queue repo] refused as for the plain build above, before refuse_flags
```

<details><summary>proof.py</summary>

```python
"""Print every notice the level-notice tests render, in full, in a throwaway home.

Run once at the start commit and once at the build; it writes only under a temporary
folder (HOME, MOXI_HOME and every XDG folder), and starts no lander, launcher or comms.
"""

import os
import sys
import tempfile
import types
from pathlib import Path

HOME = Path(tempfile.mkdtemp(prefix="notices-home-"))
for key, sub in (("HOME", ""), ("MOXI_HOME", "moxi"), ("XDG_CONFIG_HOME", "config"),
                 ("XDG_DATA_HOME", "data"), ("XDG_STATE_HOME", "state"),
                 ("XDG_CACHE_HOME", "cache"), ("XDG_RUNTIME_DIR", "runtime")):
    os.environ[key] = str(HOME / sub) if sub else str(HOME)
    (HOME / sub).mkdir(parents=True, exist_ok=True)
for key in list(os.environ):
    if key.startswith("MOXI_") and key != "MOXI_HOME":
        del os.environ[key]

from moxi_rounds import batching, cli, joining, levels, queue_file, queue_view  # noqa: E402
from moxi_rounds import settings as own  # noqa: E402
from moxi_rounds.errors import BadArgument, Refused  # noqa: E402

AFTER = hasattr(batching, "STAYING_NOTICES")
NOTICES = getattr(batching, "STAYING_NOTICES", None) or batching.URGENT_NOTICES
print(f"== {'after' if AFTER else 'before'}: home {HOME.name} (a temporary folder)")

ALONE = {"runs": "alone", "lands_while_paused": True, "side": "before"}
NEVER = {"runs": "never", "lands_while_paused": False, "side": "after"}


def member(**given):
    base = {"name": "proj1/search", "stage": "B2", "tip": "t" * 40, "main": None,
            "urgent": False, "by": "coder", "joined_at": None, "line": 1}
    return queue_file.Member(**{**base, **given})


def facts(level=None, kind=None, rank=0, as_set=None, urgent_by=None):
    record = None if level is None else {"level": level, "kind": kind, "rank": rank,
                                         "as_set": as_set or {}}
    return levels.reading(record, urgent_by)


BUILDS = [
    ("plain", member(), facts()),
    ("critical, kind red-main, rank 2", member(level="critical", as_set=ALONE, rank=2),
     facts("critical", "red-main", 2, ALONE)),
    ("old urgent", member(urgent=True, urgent_by="fixer"), facts(urgent_by="fixer")),
    ("parked in its batch", member(level="parked", as_set=NEVER),
     facts("parked", "backlog", 0, NEVER)),
    ("round unreadable, critical rank 2", member(level="critical", as_set=ALONE, rank=2),
     None),
]
TEXTS = {
    "ejected": "proj1/search B2 was ejected from proj-a's queue: the scan refused.",
    "left": "proj1/search B2 left proj-a's queue: moved.",
    "held": "proj1/search B2 is held aside in proj-a's queue: comparison did not prove "
            "the failure new.",
    "diagnosis": "proj1/search B2 is in batch abc-1, which is red: it is the suspect.",
    "halved": "proj1/search B2 is in a half of batch abc-1, which is red.",
    "confirmation": "proj1/search B2 is being confirmed alone after batch abc-1 was red.",
    "blocker": "proj1/search B2 was ejected from proj-a's queue for a conflict with "
               "proj1/other B1, which landed. Next: finish again.",
}


class Teller:
    def __init__(self):
        self.sent = []

    def can_receive(self, _name):
        return True

    def tell_many(self, to, about, key, text, **_fields):
        self.sent.append((tuple(to), about, text))

    def queue_owner(self):
        return "owner-a"


print("\n-- a member's notice (each of the seven, then a landing)")
for label, one, read in BUILDS:
    for about in [*NOTICES, "landed"]:
        teller = Teller()
        lead = None if read is None else "lead-a"
        stand_in = types.SimpleNamespace(
            teller=teller, tell_unreached=lambda *_a, **_k: None,
            people_level=lambda _n, _s, lead=lead, read=read: (None, lead, None, read),
            people_detail=lambda _n, _s, lead=lead: (None, lead, None))
        batching._Pass.tell_member(stand_in, one, about, f"{about}:key",
                                   TEXTS.get(about, "proj1/search B2 landed."))
        print(f"[{label} / {about}] {teller.sent[0][2]}")

print("\n-- the red target: owner, covered lead, director")
settings_now = own.load()
red = {"event": queue_file.RED, "head": "h" * 40, "since": "h" * 40, "owner": "lead-a",
       "owning": ["proj1/search", "B1"], "starts": True, "failures": [],
       "covers": [{"round": "proj1/search", "stage": "B1", "landing": "l" * 40},
                  {"round": "proj1/other", "stage": "B1", "landing": "m" * 40}]}
reached = []
stand_in = types.SimpleNamespace(
    settings=settings_now, repo="proj-a", teller=Teller(),
    covered=lambda _event: "The run covers: proj1/search B1 (lead lead-a), proj1/other B1 "
                           "(lead lead-b).",
    people=lambda name, _stage: (None, "lead-a" if name == "proj1/search" else "lead-b"),
    reach_owner=lambda _red, _about, _key, text: reached.append(text))
if AFTER:
    stand_in.red_fix = types.MethodType(batching._Pass.red_fix, stand_in)
batching._Pass.tell_main(stand_in, red, None)
print(f"[owner] {reached[0]}")
print(f"[covered lead] {stand_in.teller.sent[0][2]}")
print(f"[director, owner offline] {batching._Pass.director_notice(stand_in, red, reached[0], 'lead-a', 'standing')}")
differ = dict(red, starts=False, failures=[{"job": "linux", "test": "t"}])
print(f"[director, failures differ] {batching._Pass.director_notice(stand_in, differ, 'main is red.', 'lead-a', 'standing')}")

print("\n-- the pause: director and the queue's fix line")
for urgent in (False, True):
    repo = f"proj-{'u' if urgent else 'p'}"
    if urgent:
        queue_file.append(repo, {"event": queue_file.JOIN, "round": "p/old", "stage": "B1",
                                 "tip": "a" * 40, "urgent": True}, None)
    told = []
    pausing = types.SimpleNamespace(
        repo=repo, env=None, say=lambda _line: None,
        tell_director=lambda _about, _key, text: told.append(text))
    batching._Pass.pause(pausing, "the network is down", None)
    view = [line for line in queue_view.lines(queue_file.read(repo), lander_runs=False)
            if line.startswith("  fix: ")]
    print(f"[director{', old urgent waiting' if urgent else ''}] {told[0]}")
    print(f"[queue view{', old urgent waiting' if urgent else ''}] {view[0]}")

print("\n-- finish --urgent")
CASES = [("plain", None), ("level priority", {"level": "priority", "old_urgent": False}),
         ("old urgent", {"level": "normal", "old_urgent": True})]
for label, placed in CASES:
    levels.build_levels = lambda _stages, placed=placed, **_k: [placed]
    refuse = getattr(cli, "_refuse_urgent", None) or cli._refuse_urgent_over_a_level
    try:
        refuse("proj1/search", "B2")
        print(f"[{label}, queue repo] not refused: it joins")
    except Refused as exc:
        print(f"[{label}, queue repo] {exc.unmet[0].reason}\n    run: {exc.unmet[0].fix}")
if AFTER:
    print("[no queue repo] refused as for the plain build above, before refuse_flags")
else:
    try:
        joining.refuse_flags(urgent=True, leave_=False, repo=None, name="proj1/search",
                             stage="B2")
    except BadArgument as exc:
        print(f"[no queue repo] {exc}")
sys.exit(0)
```

</details>

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 832db0e6d113b061ac4a47079ebe3dd9fa1e3e75 .`
after both commits: exit 0, no output (run again after this section was added: exit 0).
My own read of `git diff 832db0e6d113..HEAD`: no home path, machine name, user name,
token or key; `secret.txt` is the existing tests' made-up file name.
