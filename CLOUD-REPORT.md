# Cloud build report: doctor-words B14 (usage, memory)

Branch `claude/cloud-build-dw-b14`, base `0ea338773ce6fd3e396a292be76bc690f43bc0fe`.
Of the brief's two slices, S1 (usage) is built, committed and pushed. S2 (memory) is left:
when S1 was committed this session's context stood at about 238k tokens, close to the
250k mark the cloud prompt sets, and S2 is in another package. The stop rule says to
start no next slice in that case.

## S1: usage

Commits `a021e112f` (usage: give the doctor rows their sentences and words) and
`771279e72`. The second rewords the notices row's comms and cache sentences from
"since …" to "as …", because `moxi-dev check --static`'s times step read "since {since}"
as a moment shown in text.

**What it built.**
- `packages/usage/src/moxi_usage/doctor.py`: every `warn` row now carries `problem`, and
  its remedy is given as `fix_words` and `fix_command`. A ready-made fix (signin's
  `signin.fix` ways out on `accounts`) stays as `fix`, beside the sentence.
  `steering` (the notices warning that already had its parts) is left as it was.
  - The command constants are now lists (`_INDEX_COMMAND`, `_PRICES_COMMAND`), and their
    texts are joined from those lists. No command is made by splitting a string.
  - `_for_reader` now compares the row's held `fix_command` with
    `pasted_line(_INDEX_COMMAND)` and `pasted_line(_PRICES_COMMAND)`. For a reader that
    `access.is_refused` refuses, it rewrites the row as
    `_replace(fix_words="<words>: the user runs <command> at their own terminal",
    fix_command=None)`, so `fix` equals those words and there is no command to copy. The
    `_NO_INDEX` rewrite of the ok row's detail is unchanged.
  - `IndexOpen` no longer carries `fix`. It carries `kind` (`_UNOPENED`, `_NEWER`,
    `_OLDER`), and the new helper `_unopened_row` gives each row that reads the index
    (`models.unpriced`, `index`, `codex.imports`) the sentence of that kind, followed by
    what that row can't tell. Nothing outside `doctor.py` read `IndexOpen.fix`; I checked
    with git grep.
  - `_optional_module` now tells three cases apart: comms or cache not installed
    (`_ABSENT`), installed without the interface usage needs (`_OLD`, read from
    `modules.load(name).interfaces`, not by matching the core's reason text), or there but
    not loading (`_BROKEN`). Each case has its own sentence and fix (`_module_fix`).
  - The `index` row collects the kinds of fault it finds (`_index_problem`): an offline
    archive lane, held rows, no pass finished, a stale index. One kind gets its own
    sentence, and an offline lane with its held rows counts as one kind. Several kinds
    share one sentence ("The token index may be incomplete or out of date"). The words
    first ask for what an index pass can't do itself, then say to index again.
- `packages/usage/src/moxi_usage/module.py`:
  - `SHORT_SUMMARY = "plan limits, context and what the tokens cost"`.
  - The `notice` timer gets `title` "Usage limit notices" and `purpose` "Tells those each
    notice row names when a usage limit passes a configured mark or resets.".
  - `ANNOUNCES` goes from 1 to 6. Schemas 2 to 5 each only allow a key: a daemon's
    switch-form `start`, a timer's `stop`, a daemon's `slice` and `stop_command`
    (`modules._START_SWITCH_SCHEMA` .. `_DAEMON_STOP_COMMAND_SCHEMA`). Usage declares no
    daemon and no timer `stop`, so raising the number asks nothing more of it.
  - A test holds that the timer's `units.digest` with the words equals the digest
    without them.
- `packages/usage/tests/rows-pending.txt` is removed: its one line was `doctor.py`.
- `packages/usage/CHANGELOG.md`: one entry.

**Changed rows** (old remedy, then sentence, words and command; "—" means none):

| row / state | old fix | problem | fix_words | fix_command |
|---|---|---|---|---|
| store, launcher sees another store | remove MOXI_USAGE_STATE_HOME from launcher service and relaunch env | Usage and the launcher's queue keep usage's records in different folders | Remove MOXI_USAGE_STATE_HOME from the launcher service's environment and from the relaunch environment | — |
| accounts, config unreadable | moxi config usage | Usage's settings cannot be read, so the accounts it counts are unknown | Show usage's settings to find what is wrong, then correct it | moxi config usage |
| accounts, sign-ins changed | signin.fix (kept, ready-made) | An account's folder is now signed in to another account / Some accounts' folders are now signed in to other accounts / Two of usage's accounts have their folders signed in to the same account / Some accounts' folders are not signed in to the accounts usage counts | (fix stays signin's text) | — |
| accounts, sign-ins changed and ignored keys | ways + " Also remove …" (kept) | <the sign-in sentence>, and some account settings are ignored | (fix stays) | — |
| models.snapshot / models.unpriced, config unreadable | moxi config usage | Usage's settings cannot be read, so how old the price table is is unknown / … so which models lack a price is unknown | Show usage's settings … | moxi config usage |
| models.snapshot, snapshot unreadable | moxi usage prices update | The saved price table cannot be read, so the shipped one is used | Fetch the price table again | moxi usage prices update |
| models.snapshot, no date | moxi usage prices update | The price table in use carries no date, so how old its prices are is unknown | Fetch the newest price table | moxi usage prices update |
| models.snapshot, past max age | moxi usage prices update | The price table in use is older than usage allows, so its prices may be out of date | Fetch the newest price table | moxi usage prices update |
| models.unpriced, models lack a fact | prices update, or moxi config usage when the snapshot is fresh | A model in use lacks a fact in the price table, so some of its figures are estimated or unknown / Some models in use lack a fact in the price table, so some figures are estimated or unknown | Fetch the newest price table / Add a [[model]] row for it (for each) to usage's settings, since the price table fetched lately lacks it (them) too | prices update / moxi config usage |
| models.unpriced, index can't be read (sqlite) | moxi usage index | The token index cannot be read, so which models lack a price is unknown | Index the sessions again | moxi usage index |
| models.unpriced / index / codex.imports, index newer | upgrade moxi-usage | The token index was written by a newer usage, so <what the row can't tell> | Upgrade moxi-usage to the version that wrote it | — |
| same three, index older | moxi usage index | The token index is from an older usage, so <…> | Bring the token index up to this usage | moxi usage index |
| same three, index can't be opened | — | The token index cannot be opened, so <…> | — | — |
| index / codex.imports, status unreadable | moxi usage index | The token index cannot be read, so whether its counts are up to date is unknown / … whether Codex rollouts are counted twice is unknown | Index the sessions again | moxi usage index |
| index, offline archive lane(s) (with or without their held rows) | moxi usage index | An archive folder did not answer on the last pass, so its sessions' counts are from before / Some archive folders … | Make each archive folder answer, for example by connecting its drive[, and make each source the detail names readable], then index the sessions again | moxi usage index |
| index, held rows | moxi usage index | Some sessions could not be read on the last pass, so their counts are from an earlier pass | Make each source the detail names readable, then index the sessions again | moxi usage index |
| index, no pass finished | moxi usage index | No pass over the sessions has finished, so the token counts may be short | Index the sessions again | moxi usage index |
| index, stale | moxi usage index | The token index has not been brought up to date for over a week, so recent tokens may be missing | Index the sessions again | moxi usage index |
| index, several kinds | moxi usage index | The token index may be incomplete or out of date | the joined words above | moxi usage index |
| codex.imports, imports file unreadable | — | Codex's imports file could not be read, so an imported rollout may be counted twice | Make Codex's imports file readable, then index the sessions again | moxi usage index |
| codex.imports, desktop originator alone | — | A Codex rollout carries only the desktop app's import mark, so it may be counted twice / Some Codex rollouts … they … | — | — |
| codex.imports, both | — | Some Codex rollouts may be counted twice, for the two reasons the detail gives | — | — |
| points, config unreadable | moxi config usage | Usage's settings cannot be read, so the accounts' plans and evidence are unknown | Show usage's settings … | moxi config usage |
| points, index can't be read | moxi usage index | The token index cannot be read, so how many tokens each account's windows rest on is unknown | Index the sessions again | moxi usage index |
| points, readings store newer | upgrade moxi-usage | The readings store was written by a newer usage, so the accounts' window readings are unknown | Upgrade moxi-usage to the version that wrote it | — |
| points, readings store unreadable | — | The readings store cannot be read, so the accounts' window readings are unknown | — | — |
| marks, config unreadable | moxi config usage | Usage's settings cannot be read, so no old marks were cleared | Show usage's settings … | moxi config usage |
| marks, could not delete | — | Some old usage marks could not be deleted, so they are kept for now | — | — |
| marks, ceiling on with a 0 limit | CEILING_FIX | The worker ceiling is on, but a limit of 0 lets every call through | Set both limits above 0: moxi config set usage ceiling.warn_tokens <tokens> and moxi config set usage ceiling.hard_tokens <tokens> | — |
| notices, config unreadable | moxi config usage | Usage's settings cannot be read, so whether limit notices are sent is unknown | Show usage's settings … | moxi config usage |
| notices, comms absent / old / broken | moxi install usage --with comms | Limit notices are recorded but not sent, as comms is not installed / the installed comms is too old / comms cannot be loaded | Install comms / Upgrade moxi-comms / See why comms does not load | moxi install usage --with comms / — / moxi doctor comms |
| notices, cache absent / old / broken | moxi install cache | A notice may wake a session whose cache has gone cold, as cache is not installed / the installed cache is too old / cache cannot be loaded | Install cache / Upgrade moxi-cache / See why cache does not load | moxi install cache / — / moxi doctor cache |
| notices, record unreadable | moxi doctor usage | Usage's record of limit notices cannot be read, so which were sent is unknown | — | — |
| notices, refused | moxi doctor comms | Comms refused a limit notice, so it did not reach its recipient / Comms refused some limit notices, so they did not reach their recipients | See what comms' own checks find | moxi doctor comms |
| notices, no outcome | moxi doctor comms | A limit notice has no outcome from comms, so whether it arrived is unknown / Some limit notices … they … | See what comms' own checks find | moxi doctor comms |
| notices, window not given | moxi config usage | A notice row names a window its harness does not report, so it never fires / Some notice rows … | Correct the window of each notice row the detail names, in usage's settings | moxi config usage |
| windows, config / opened / newer / columns / read | moxi config usage / — / upgrade moxi-usage / — / — | <Usage's settings cannot be read / The readings store cannot be opened / was written by a newer usage / lacks what a window reading needs / cannot be read>, so which limit windows were read is unknown | config words / — / upgrade words / — / — | moxi config usage / — / — / — / — |

**Tests.** `packages/usage/tests` in full, at -n 2: **3419 passed, 5 skipped**, in 71 s.
The base gave 3376 passed and 5 skipped. Each test that reaches a changed row asserts its
`problem`, its whole `fix_words` and its command. `test_a_reader_refused_the_command_is_told_the_user_runs_it`
covers both readers for each row and state that names `moxi usage index` or
`moxi usage prices update` (11 cases). Browser tests (`-m browser`, Chromium, -n 2):
**234 passed** in 589 s. After the second commit, test_notices.py and test_doctor.py were
run again: 159 passed. `moxi-dev check --static` failed one step at a021e112f: times,
on the two sentences above. At 771279e72, `--only times` passes for usage; the whole
`--static` was not run again. `moxi-dev check --only names` on packages/usage passes, `moxi-dev check
--only lint` on packages/usage passes (sync pass, lint pass, deptry clean), and ruff on
the touched files is clean.

Changed test files (Windows and macOS owe a run): `test_doctor.py`, `test_notices.py`,
`test_cli_access.py`, `test_signin.py`, `test_ceiling.py` and `test_index_cloud.py`,
all under packages/usage/tests.

**Tests elsewhere that name the timer.** A git grep of every other package's tests for
`moxi-usage-notice`, `"notice"` and `Usage limit notices` finds nothing, so no other
package's test changes.

**Rows, or variants of a row, that no test reaches:** the sign-in sentences for several
moved accounts, for two accounts sharing an account, and for both at once
(`_signin_problem` in `packages/usage/src/moxi_usage/doctor.py`). The existing signin
tests reach only the single "now signed in to another account" case, and that case is
asserted. The "comms or cache old/broken" sentences are reached through a stand-in for
`_optional_module`, and `_optional_module`'s own three outcomes through a stand-in for
`modules.load`.

**What the next slice must know.** Memory's `module.py`, `doctor.py` and `ingest.py` are
untouched. `packages/memory/tests/rows-pending.txt` still lists `doctor.py` and
`ingest.py`.

## Decisions the design left open

- **The notices record that can't be read has no fix now** (weight: small; forecloses
  nothing). Its old fix was `moxi doctor usage`, the very command that shows the row. I
  found no true remedy to give: moving the record aside would refire notices. Naming
  one later is a one-line change.
- **Rows with a fault and no remedy today:** `codex.imports` with the desktop originator
  alone, and with both faults at once; `marks` when files could not be deleted; `points`
  and `windows` when the readings store can't be read or opened, or lacks columns; and
  every index row when the index can't be opened. Each says only what it can't tell. One
  of them gets words: `codex.imports` with the imports file unreadable ("Make Codex's
  imports file readable, then index the sessions again").
- **Upgrading moxi-usage, moxi-comms or moxi-cache** is given in words alone. No core verb
  upgrades one package the same way on every install, so there is no single command to
  give.
- **The `accounts` sign-in fix stays ready-made** (`signin.fix`, which `moxi usage
  accounts` and the limits note print too). With ignored keys as well, the row keeps
  today's `<ways> Also remove those keys …` as `fix`. The ok row with ignored keys alone
  keeps its state and its `fix`.
- **`IndexOpen.fix` is replaced by `IndexOpen.kind`** (weight: small). Nothing outside
  `doctor.py` read it. `IndexOpen` stays in `__all__`.

## The cloud session

- **The notes copy:** /home/user/moxi-notes, beside the checkout. 760M on disk, 36,601
  files. I could not tell how long its clone took: it was there before my first command.
  Files read in it, all under notes/designs/doctor-words: cloud-prompt-b14.md,
  brief-b14-build-1.md, base-b14-1.md (all of it), note-b14.md and slices-b14.txt, the
  B25 and B9-split parts of lead-notes.md, and section 7 of
  notes/designs/ui-services-facts/design.md. I did not read b25-build.md or
  verify-b12/b13/b28-…-vb1.md; the note's summary of their faults is what I checked my
  rows against. No file I was sent to was missing.
- **What this session could not do that the lead's computer does:**
  - The moxi rounds commands (claim, next, check, switch, finish): there is no round store
    here. No switch was added.
  - The test machines: no mini-2 (Windows), no mac-1 (macOS), no moxi remote run.
  - The commit step's `moxi repo rules` and its Commit-Check trailer: this repo has no such
    rules here, so I committed with a plain message ending `[skip ci]`.
  - Skills: commit and module-shaping are not here. For naming and the shared lists I
    read CONTRIBUTING.md instead. The one new public name, `SHORT_SUMMARY`, follows the
    other modules that already carry it.
  - Firefox and WebKit runs, and a render set.
- **Installed or worked around, and what each cost:**
  - `/etc/uv/uv.toml` native-tls, a `checker` user, uv and the CA bundle copied: about 1 min.
  - tini from apt: about 1 min, run in the background.
  - Chromium 1243 symlinked as the 1248 that Playwright asks for: about 1 min.
- **Times (UTC):** first command 09:18:00, last push (this report) about 09:48. Test and
  check runs took about 17 minutes of the wall time, some of it in the background beside
  other work: the base baseline (76 s), the whole suite (71 s), the browser suite (589 s),
  `--static` (182 s), and the shorter targeted runs and checks.
- **Tokens** (this session's transcript, summed once per message id, taken at 09:47 UTC):
  input_tokens 197, cache_read_input_tokens 17,550,317, cache_creation_input_tokens
  225,589, output_tokens 75,763, over 104 requests.

## Hand-in

state: left
left: S2, memory: its rows and the record in ingest.py, its short line and the ingest timer's words, with their tests, its waiting list and changelog (packages/memory; nothing of it is in the tree)
owed: Windows run: on mini-2, in the checkout, `uv run --locked python -m pytest -n 2 packages/usage/tests/test_doctor.py packages/usage/tests/test_notices.py packages/usage/tests/test_cli_access.py packages/usage/tests/test_signin.py packages/usage/tests/test_ceiling.py packages/usage/tests/test_index_cloud.py`
owed: macOS run: the same command on mac-1
owed: Firefox and WebKit browser runs of usage: `uv run --locked python -m pytest -n 2 -m browser packages/usage/tests` with each of those browsers
owed: the render step at the tip, and `moxi rounds check moxi/doctor-words B14 --wait` from the lead or the queue
owed: `moxi-dev check --static` once more at the tip (at a021e112f only its times step failed; 771279e72 fixes that and `--only times` passes)

S1 (usage) is built in commit a021e112f on claude/cloud-build-dw-b14, with usage's whole
suite green. S2 (memory) is left, unstarted, to a fresh builder working from this branch.
Its scope is unchanged from note-b14.md. Look out for these in memory:
- `_unreadable` and `search.missing_index` return a text and a fix that status, search
  and the start line print too.
- `moxi memory reindex` loses sessions when old sessions are off, so there it goes in
  the words, with what is lost, and gets no `fix_command`.
- `folders` joins four remedies.
- `ingest.py`'s record: change only its one call.
