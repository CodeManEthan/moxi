# Cloud report: rounds target-systems read and gate

Start commit: `459cdaa39a3ddaa7995ddb368cf69d1190374a45` (tip of origin/ci/main, present).
Branch: `claude/cloud-cc-b5-cloud-checks-system-check`. Build commit: `18b3a976d`
(one commit, last line `[skip ci]`).

## What was built, file by file (all in packages/rounds)

- `src/moxi_rounds/system_check.py` (new). The read and its gate, shaped like
  `cloud_check.py` (docstring, constants, `__all__`):
  - `unreadable(settings, repo, systems)`: the up-front refusals (no `ci`, a target
    system missing from `ci.systems`, `gh` not on PATH via `shutil.which`), each with
    its fix.
  - `proof_ref` / `plain_ref` / `push_commands` / `push_lines`: the proof ref
    `ci.ref_for(full_ref, f"{merge_base[:12]}-{branch}")` and the push/delete lines
    plus the push-word line.
  - `read_systems`: maps the first full workflow's path to its id with the setting's
    `ids`; `gh run list --commit <tip> --json databaseId,workflowDatabaseId,headSha,headBranch,status,conclusion,createdAt,url --limit 100 [--repo ...]`;
    `proof_run` takes the newest run of that workflow with `headSha == tip` and
    `headBranch` starting with `ci.prefix_of(full_ref)`. Jobs come from
    `ci.run_jobs`, and each system's jobs are matched with `ci.matches`. Readings
    are pending, skipped, cancelled, green or red (`system_reading`). A red system's
    failures come from `gh run view <run> --log-failed` (`queue_ci.LOG_FAILED`,
    imported) with `failures.failed_jobs`, `tests_of_log` and `of_run`. The reference
    is `gh run list --branch <systems_reference> ...`, newest completed run of the
    same workflow, filtered to the same system's jobs; `failures.new` gives the
    build's own failures.
  - `read(...)`: the write path (gate via `checking.look_build`, the gh reads with the
    lock released, `moved_since` re-check, then the `systems.read` append). A failed gh
    read raises `Refused` naming the command and records nothing.
  - `owed` / `why_not` / `newest`: the gate's lines (each starts with `OWED`).
- `ci.py`: `Declared.systems`, `Declared.systems_reference`, `Declared.system_jobs`,
  parsed in `declared`; `branch_problem` (git's branch-name rules, no git call); docstring.
- `settings.py`: `systems` and `systems_reference` added to `_CI_KEYS` in sorted
  order; `_check_systems_keys` and `_check_systems` are called from `_check_ci`.
- `events.py`: new `systems.read` event, registered in `state.py` `_HANDLERS`,
  `board.py` labels and `EVENT_STEPS` (check step), and `builds.py` `READINGS` (it
  carries commit and merge_base) with its docstring.
- `steps.py`: `Seen.systems` (`system_check.Now`); every done-at-the-tip path of
  `_check` goes through `_checked`. That returns DONE only when the stage names no
  systems or its read is met; otherwise READY/WAITING with `owes`. A finished build
  is unchanged.
- `checking.py` `seen_of`: fills `Seen.systems` from the settings, so steps reads no
  settings itself.
- `finish_gates.py`: gate 3's fix becomes `moxi rounds check ROUND B<n> --systems`
  when the check step owes only the systems read; docstring.
- `cli.py`: `--systems` flag and help. `_systems_read` refuses it with --step,
  --full, --again, --wait, --local, --lane or --urgent, prints one line per system and
  exits 0 only when every system is met. `_proof_push` prints the push lines after a
  passing run here (scoped or `--full`), a green check by CI, a green cloud result, and
  an `--if-due` NotRun that yielded to a passing run at the tip.
- `commission_block.py`: `_systems_line` push clause now names
  `<full_ref prefix><B12>-<branch>` and says `moxi rounds check` prints the commands;
  docstring.
- `commissioning.py` `_look`: refuses a stage with systems (a design's stage or
  `--system`) through `system_check.unreadable`; docstring.
- `freezing.py`: `system_problems(block, settings)`, raised as block problems beside
  `mark_problems` in `freeze`; in `__all__`.
- `design_block.py`: docstring line on the lead's push now names the proof ref.
- `README.md`: the `check` verb row; "Target systems" rewritten (block line, the
  refusals, the push line, the `--systems` read, the gate and its holds, what removes
  the proof ref); the `ci` table gains `systems` / `systems_reference` with an example.
- `CHANGELOG.md`: one Unreleased entry.

## Tests

New file `tests/test_system_check.py` (58 tests):
- Config: both keys are taken and parsed. Each refusal (not a table, unknown system,
  empty/non-string/empty-string list, an entry twice, `systems` without `full_ref`,
  without `systems_reference`, `systems_reference` without `systems`, a bad or empty
  branch name) names its key and fix. An unknown ci key is still refused.
- Run choice: newer runs of the same commit under `ci/work` and `work` (and another
  workflow, and another commit) are passed over, and the older ci-full run is read. The
  exact `gh run list --commit` argv is checked, with `--repo` from `ci.gh_repo`. No
  ci-full run reads absent. The reference is read with `--branch main`, never `--commit`
  (recorded argv), and `gh run view 5 --log-failed --repo owner/name` is used.
- Own or excused: (a) a reference failing X only on windows means own; (b) a reference
  failing X on another macos job means excused and met; (c) reference with no macos
  jobs / a cancelled macos job / only skipped macos jobs / no reference run excuses
  nothing; (d) a failing windows job is never read for a macos-only stage (no
  `run view`, no `--branch` call); (e) a no-test job failure is excused only by the
  same job failing with no test named.
- Readings: pending (run going; a job going), cancelled, skipped (every matching job
  skipped; no job matching), a skipped job beside a passed one is green, an exactly
  named job matches.
- Push line: parametrized over a run here and a cloud result, plus a check by CI. The
  output holds the exact push and delete commands with the recorded merge-base's 12
  digits and the branch, and the push-word line. The bare remote holds no ci-full ref.
  A red check prints no push line; a stage with no systems prints nothing new. The
  commission block line names `ci-full/<B12>-work`.
- Record: the event holds every field (stage, commit, merge_base, systems, run, ref,
  reference, reference_run, per-system reading/own/excused). The CLI lines and exit 1
  are checked. An absent read prints the push command. A failed gh read records
  nothing and names `gh run list --commit`. `--systems` is refused for a stage with no
  systems and with each of the seven flags.
- Gate: parametrized over check_by local, ci and cloud. `joining.join` is refused at
  gate 3 with no read, then absent (push command), pending, skipped ("the run didn't
  test macos, the system the stage fixes; push the tip to ci-full/work, which runs every
  job") and own failure ids, each with the `--systems` fix, and joins once a met read is
  at the tip. A met read at an older tip doesn't count. A stage with no systems joins as
  before. The check row is READY and owes the read, `moxi rounds next` prints it, and a
  repo whose `ci.systems` dropped the system holds with a fix naming the config.
- Refusals: commission (a design's stage and `--system`) and freeze are each refused
  for no ci table, no `ci.systems` entry, and gh not on PATH (PATH = an empty folder),
  each naming its fix. Commission goes through with everything set.

Updated: `test_events.py` (event set); `test_commission.py`, `test_commission_block.py`,
`test_stages.py`. Those tests commission or fold a stage with systems, which the new
refusal now requires to be readable: they get a `systems_readable` fixture (a ci table
naming both systems, and a stand-in gh on PATH). The expected target-systems lines now
carry the new push clause. The "no full_ref" block test now calls `_systems_line` after
the config drops `ci`, since a commission without `full_ref` is now refused.

## Suites run (sandbox: root behind a TLS proxy, tests as a plain user, UV_PYTHON=3.12)

- rounds, whole suite, `-n 4`: **6855 passed, 68 failed, 5 skipped in 582 s**. All 68
  failures are in `tests/test_rule.py` and fail the same way on the untouched start
  commit (stashed and re-run: 68 failed, 99 passed). The cause is the sandbox's
  Python 3.12.3: its argparse refuses `rule TARGET --text ... Q1` with "unrecognized
  arguments: Q1", an order newer 3.12 patch releases accept. Not from this change.
- `tests/test_system_check.py` 5 times under `-n 2`: 58 passed each time (9.7 s, 49.9 s,
  9.9 s, 9.7 s, 9.9 s; the 49.9 s run looks like machine load, since nothing in these
  tests sleeps or polls). The tests start subprocesses (stand-in gh, git) but don't wait
  on time.
- `uv run --locked moxi-dev check --static`: **exit 0** (names, ruff, refs, pronouns,
  machine text, times, reads all pass).
- `uv run --locked moxi-dev check --only lint`: rounds passes (contracts kept, no
  undeclared deps). The step exits 1 on **moxi-dev**: `tests/test_kit.py:832 DEP001
  '_wmi' imported but missing`. `_wmi` is a Windows-only stdlib module that deptry on
  Linux doesn't know. This is untouched code and the sandbox issue the brief foresaw.
- Browser tests: none in the rounds suite were run or counted (5 skips).

## Scan

`moxi publishing scan --ci --rev HEAD --from 459cdaa39a3ddaa7995ddb368cf69d1190374a45 .`
first exited 3, with one hit: the build commit message's `Claude-Session:` trailer
(session-link rule). I took the trailer out of the message, rebuilt both commits and
ran the scan again; that run's result is in the final message. The code and tree are
unchanged.

## Decisions the design left open

1. Minor: the two config keys' cross-refusals (`systems` without `full_ref` or
   `systems_reference`; `systems_reference` without `systems`) are each raised on the
   key that's set, naming the key to add. Forecloses nothing.
2. Minor: the commission block's push clause reads "before finish your lead pushes
   your checked tip to ci-full/<B12>-<branch>, <B12> its merge-base's first 12 hex
   digits; moxi rounds check prints the commands". `<B12>` is written literally, since
   the merge-base isn't fixed at commission.
3. Minor: the entry point is `moxi rounds check ... --systems`, as designed. I kept it:
   it reuses the check verb's stage resolution (worktree or ROUND B<n>) and the
   build's step-1 conditions (`checking.look_build`). That means the read needs the
   worktree here and clean, as any check does.
4. Minor: the readings follow the design (pending > skipped > cancelled > green/red).
   A job that ran with a conclusion that is neither success nor one of
   `failures.FAILED_CONCLUSIONS` (for example `neutral` or `action_required`) is
   counted as a failure with no test named, so it can't read as met by default.
5. Minor: with several full workflows, the read uses the first of
   `Declared.full_workflows`. Moxi has one (ci.yml). Nothing refuses more.
6. Minor: the reference run is read only when some system reads red, so a
   green/pending/skipped read records `reference_run: None`. This saves gh calls and
   loses nothing the gate reads.
7. Minor: the event is named `systems.read`. It also records the proof run's `url`
   (an extra field) for the CLI line.
8. Minor: the push line also prints after `--if-due` yields to a passing run at the
   tip, which is a "check finds the tip checked".
9. Minor: the gate's absent line uses the merge-base of the newest check record or
   read at the tip; with none it prints `<B12>`.
10. Minor (scope): 22 files changed, past the brief's "about 15". The design's own
    list is ~18; the rest are three existing tests the new refusal reaches and one
    stale docstring line (design_block.py). Nothing outside rounds, and none of the
    busy files (lander, batching, queue_*, rendering, closing, ending) is edited.
    `queue_ci.LOG_FAILED` is only imported.

## Gap to report (no code added, as asked)

`ci_refs` doesn't remove the proof ref `ci-full/<B12>-<branch>` at a build's end. It is
not the name `full_ref` gives the branch, and no record names it as pushed. The keep
rule doesn't keep it for an open build either. The README says what is true: the lead's
printed delete command removes it, and `moxi rounds drop --leftovers --refs` lists one
that is left (it sits under `full_ref`'s prefix).

## Deploy steps for the lead (not done here; no live config edited)

Moxi's own switch-on, in `[projects.<moxi key>.ci]` (it already needs `full_ref`,
e.g. `full_ref = "ci-full/{branch}"`, beside `ref`). Suggested values, read from
ci.yml's job names:

```toml
systems_reference = "main"

[projects.<moxi key>.ci.systems]
macos = ["other (macos-latest, *)", "rounds-macos (*)", "every-os (macos-latest, *)",
         "browser-other (*, macos-latest, *)", "web (macos-latest)"]
windows = ["other (windows-latest, *)", "rounds-windows (*)", "every-os (windows-latest, *)",
           "browser-other (*, windows-latest, *)", "secrets-windows", "web (windows-latest)"]
```

No store migration: `systems.read` is a new event type, and old logs read as before.

## Before the local checks

- From the switch-on, any stage with `systems` in a project without `ci.systems`
  (or with gh missing) is refused at commission and fold. An open build that names
  systems holds at gate 3 until a met `--systems` read is at its tip.
- The test_rule.py and moxi-dev `_wmi` failures above are this sandbox's (Python
  3.12.3 / Linux deptry); expect them to pass on the local checks.
