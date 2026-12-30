# Cloud build report: doctor-words B14, second builder (S2, memory)

Branch `claude/cloud-build-dw-b14-build-2`, started from the first builder's tip
`fa546f69737a6f316359f542caa6e4ec7d420842` (the brief's `c6d0ace3ec`). S1 (usage) is the
first builder's and is left as it is: I saw no fault in it, and changed nothing in
packages/usage.

## S2: memory

Commit `6dc71ae45` (memory: give the doctor rows their sentences and words). The removal of
`packages/memory/tests/rows-pending.txt` went into the notes commit before it, `533bb25e3`,
by mistake: the file was staged when I committed the notes. That commit is pushed, so I
left it as it is. memory's contract test fails between `533bb25e3` and `6dc71ae45` only.

**What it built.**
- `packages/memory/src/moxi_memory/doctor.py`: every `warn` and `fail` row now carries
  `problem`, and its remedy is given as `fix_words` and `fix_command` (a list, quoted by
  the core's `pasted_line`). No row keeps a ready-made `fix`: memory writes all of its own.
  - A small `_Fault` (sentence, words, command) and `_faults_row`: one fault gives its own
    sentence and remedy; several give one sentence true of all of them, and the words of
    each, joined with ". ". The command is the first fault's; a later fault's command
    stands in brackets in the words, and one already given adds nothing.
  - Command constants are lists (`CONFIG_COMMAND`, `REINDEX_COMMAND`, `INGEST_COMMAND`,
    `UPDATE_SESSIONS_COMMAND`, `UPDATE_MEMORY_COMMAND`, `SETUP_COMMAND`, `ON_LIST_COMMAND`,
    `SECRETS_COMMAND`, `REPO_INSTALL_COMMAND`), and the old text constants (`CONFIG`,
    `REINDEX`, `UPDATE_SESSIONS`, `ON_LIST`, `REINSTALL`) are joined from them. Tests hold
    `SETUP_COMMAND` to `setup.SETUP_LINE`, `INGEST_COMMAND` to `setup.INGEST_LINE` and
    `REPO_INSTALL_COMMAND` to `export.REPO_INSTALL`. No command is made by splitting a
    string.
  - `_unreadable` now returns its text and a `_Fault`. Its text is unchanged (only the
    doctor calls it). With old sessions off it tells three cases by `why_it_stays`: newer
    (update memory, with the command), can't be read now (words alone: try again, or
    enable and reindex, losing each session whose file is gone), and damaged or gone,
    where `moxi memory reindex` alone loses what the index held from before memory was set
    up: the command stands in the words whole, with what goes and
    `moxi memory old-sessions enable` first, and there is no `fix_command`. With old
    sessions on, the command is `moxi memory reindex`, as before. A pointer that can't be
    read gets words ("Make the file the detail names readable again") where it had no fix.
  - `search.missing_index` is untouched (cli, connector and its tool print its text too).
    The new `_missing` reads which case it is from `scope.imported_from` and by comparing
    its returned command with `setup.SETUP_LINE` and `setup.INGEST_LINE` (constants, not a
    phrase). The imported case builds its own list `["moxi", "memory", "import", <source>]`,
    so the source is quoted once by `pasted_line`, not by hand as `missing_index` quotes it;
    a test holds it for a source with a space and one with backslashes. The detail keeps
    `missing_index`'s text.
  - The `ingest` row: a too-old sessions, the index missing or unreadable, a harness with no
    walk after the first read, compressed Codex rollouts, and a request waiting too long are
    each a fault of their own.
  - The `folders` row tells apart: an archive folder not read whole, a live folder that
    didn't answer, an archive folder that lists nothing though it held sessions (no longer
    also counted as "not read whole", so it gets one remedy), a folder sessions' config no
    longer names, a folder no walk has listed yet (it had the answer remedy before, though
    its line says no walk has listed it), and a cowork or cloud folder that didn't answer.
    `ANSWER_FIX`, `LIVE_FIX`, `EMPTIED_FIX` and `REMOVED_FIX` are now the words of each.
  - The `export` row records a kind with each problem line as it finds it (no matching of
    another file's phrase); `_clone_problem` returns the kind with its text.
  - `links` keeps its one row; each module that fails to load is a fault.
- `packages/memory/src/moxi_memory/ingest.py`: the one `doctor.record()` in `main` is split
  in three, in the same `except` block: `PartialDamage` keeps its ready-made `fix` beside a
  sentence of memory's own (the exception's `problem` stays in the record's text, which
  holds the error); an index a newer memory wrote gets "Update memory" with its command;
  anything else gets "Start an ingest again" with `moxi memory ingest`. The key, the text,
  and when it is written and cleared are unchanged. Nothing else in ingest.py changed.
- `packages/memory/src/moxi_memory/module.py`: `SHORT_SUMMARY = "searches your past
  sessions"`; the `ingest` timer gets `title` "Memory catch-up read" (beside its switch's
  label, "Hourly catch-up read") and `purpose` "Reads the session transcripts that changed
  since the last walk into memory's index, so they can be searched."; `ANNOUNCES` goes from
  1 to 6. Schemas 2 to 5 each only allow a key of a daemon or a timer's `stop`, and memory
  declares no daemon and no `stop`, so 6 asks nothing more of it. A test holds that the
  timer's `units.digest` with the words equals the digest without them, and that
  `modules.words_schema_problem` finds nothing.
- `packages/memory/tests/rows-pending.txt` is removed (it listed doctor.py and ingest.py).
- `packages/memory/CHANGELOG.md`: one entry.

A `git grep` for `Row(` and `record(` in packages/memory/src finds no other doctor row or
record: `connector/__init__.py` builds the connector's `StatusRow`s, and `rows.py` and
`table.py` have `Row`s of their own.

**Changed rows** ("—" means none; a command in brackets stands in the words):

| row / state | old fix | problem | fix_words | fix_command |
|---|---|---|---|---|
| config, fail | moxi config memory | Memory's settings cannot be read, so memory cannot run as set | Show memory's settings to find what is wrong, then correct it | moxi config memory |
| any check that raised, fail | — | This check stopped on an error, so what it looks at is unknown | — | — |
| index, not set up | moxi install memory --setup-only | Memory is not set up yet, so there is nothing to search | Set memory up | moxi install memory --setup-only |
| index, nothing read yet | moxi memory ingest | No session has been read into the index yet, so there is nothing to search | Start an ingest, which reads what changed into the index | moxi memory ingest |
| index, imported index gone | moxi memory import <source> (quoted by hand) | The index imported from an export is gone, so there is nothing to search | Import the export again | moxi memory import <source> (pasted_line) |
| index, setup record unreadable | moxi doctor memory | There is no index yet, and memory cannot read its setup record to say why | — | — |
| index, pointer unreadable, fail | — | The file that names the index in use cannot be read, so memory reads and builds nothing | Make the file the detail names readable again | — |
| index, unreadable, old sessions on | moxi memory reindex | The index cannot be read, so past sessions cannot be searched | Build the index again from the session files | moxi memory reindex |
| index, unreadable, off, newer | moxi install memory | The index was written by a newer memory, so this memory cannot search it | Update memory | moxi install memory |
| index, unreadable, off, can't be read now | — | The index cannot be read just now, so past sessions cannot be searched | Try again once it can be read. If it never can, turn old sessions on and build it again, which loses each session whose file is gone: moxi memory old-sessions enable, then moxi memory reindex | — |
| index, unreadable, off, damaged or gone | moxi memory reindex | The index cannot be read, so past sessions cannot be searched | Build it again with moxi memory reindex, which loses what it held from before memory was set up, as old sessions are off. Run moxi memory old-sessions enable first to read again what still has a file | — |
| index, redact version below secrets' | moxi memory reindex | Rows stored under an older redaction may hold secrets that the installed one hides | Build the index again, which redacts every stored row anew | moxi memory reindex |
| index, a rebuild did not finish | moxi memory reindex | A rebuild of the index stopped before it finished, and none has finished since | Build the index again from the session files | moxi memory reindex |
| index, first read held open | — (or reindex beside another fault) | The first read of past sessions is held open, as a live sessions folder could not be listed | — | — |
| index, several | moxi memory reindex | The index is out of date or incomplete, for the reasons the detail gives | the first rebuild's words | moxi memory reindex |
| ingest, sessions too old | moxi install sessions | Memory leaves out a harness's sessions / some harnesses' sessions, as the installed sessions is too old to read them | Update sessions | moxi install sessions |
| ingest, no index | the index row's | No session is read into memory yet, as there is no index | the index row's words | the index row's command |
| ingest, index unreadable | the index row's | No session can be read into the index, as the index cannot be read | the index row's words | the index row's command |
| ingest, a harness with no walk | moxi memory ingest | No walk has read a harness's sessions yet / some harnesses' sessions yet, so its / their newest may be missing | Start an ingest, which reads what changed into the index | moxi memory ingest |
| ingest, compressed rollouts | moxi memory ingest | A Codex session is / Some Codex sessions are not searchable, as Codex compressed it / them in a form sessions cannot read | — | — |
| ingest, request waiting too long | moxi memory ingest | A request to read sessions has waited too long, as no ingest has taken it up | Start an ingest, which takes up the waiting request | moxi memory ingest |
| ingest, several | joined | Some sessions are not read into memory, for the reasons the detail gives (no index) / Some sessions may be missing from memory, for the reasons the detail gives | each fault's words | the first fault's |
| folders, archive not read whole | ANSWER_FIX | An archive folder was / Some archive folders were not read whole on the last run, so its / their sessions may be out of date | Make each archive folder the detail names answer, or take it off sessions' config, and its sessions leave at the next moxi memory reindex | — |
| folders, live folder | LIVE_FIX | A live sessions folder did / Some … did not answer the last run, so its / their newest sessions may be missing | A live folder answers again once a session lands there. To stop reading its harness, take that harness out of memory's harnesses setting | — |
| folders, archive emptied | ANSWER_FIX; EMPTIED_FIX | An archive folder lists / Some archive folders list nothing, though it / they held sessions before | Make each archive folder the detail names list its sessions again. One emptied on purpose comes off sessions' config, and its sessions leave at the next moxi memory reindex, unless old sessions are off | — |
| folders, no longer named | for a folder no longer named: REMOVED_FIX | A folder read before is / Some folders read before are no longer named in sessions' config, so its / their sessions may leave | Put each folder the detail names back in sessions' config, or let its sessions go | — |
| folders, never listed | ANSWER_FIX or LIVE_FIX | No walk has listed a sessions folder / some sessions folders yet, so its / their sessions are not in the index yet | Start an ingest, which reads what changed into the index | moxi memory ingest |
| folders, cowork or cloud folder | — | A sessions folder did / Some sessions folders did not answer the last run, so its / their sessions may be out of date | — | — |
| folders, several | joined | Some sessions folders were not read as set, for the reasons the detail gives | each kind's words | the first with one |
| sets, unknown set(s) | moxi config set memory redact.sets --remove <first> / moxi config unset memory redact.sets | Memory names a redaction set / redaction sets secrets does not have, so every ingest stops | Take the unknown set out of memory's redaction sets / Take the first unknown set out …, then each other the detail names the same way / Go back to memory's default redaction sets | the same two commands |
| sets, a set can't run | moxi doctor secrets | A redaction set cannot run, so every ingest stops | See what secrets' own checks find | moxi doctor secrets |
| export, a set can't run | moxi doctor secrets | A redaction set of the export cannot run, so every export stops | See what secrets' own checks find | moxi doctor secrets |
| export, folder not there | — | An export folder is / Some export folders are not there, so its / their projects' sessions are not exported | Clone each project's private export repo into the export folder the detail names for it | — |
| export, project refused | — | A project / Some projects of the export settings cannot be exported, as the detail says | — | — |
| export, own checkout | — | An export folder is / Some … are in its / their project's own repo, so its export is / their exports are refused | Clone the project's private export repo into a folder of its own, and name that folder in memory's export.dirs | — |
| export, no clone or no origin | — | An export folder is not a git clone with a remote to push to, so its export cannot be pushed (and plural) | Make each export folder the detail names a clone of the project's private export repo | — |
| export, git can't say | — | Git cannot say whether an export folder / some export folders can be pushed from, so its / their export(s) may not be pushed | — | — |
| export, push address refused | — | An export folder pushes / Some … push to a public repo or the project's own, so its export is / their exports are refused | Point origin of each export folder the detail names at a private export repo of its own | — |
| export, address not asked | — | Where an export folder pushes / some export folders push to could not be checked, so its / their export(s) was / were not pushed | — | — |
| export, git couldn't say (no repo) | — | Git could not say where an export pushes to, so whether that is safe is unknown | Check that origin of the export folder the detail names is not the project's own repo before you push | — |
| export, repo not linked | — | Repo is not linked, so an export writes its files and you commit and push them | Install repo beside memory | moxi install memory --with repo |
| export, several | — | Some exports cannot go as set, for the reasons the detail gives | each kind's words | the first with one |
| start, listener rows don't import, fail | reinstall memory: moxi install memory | Memory's start hooks cannot be loaded, so it adds nothing when a session starts | Install memory again | moxi install memory |
| start, skipped | moxi install memory / ON_LIST / — | Turns skips memory when a harness's session starts / some harnesses' sessions start, so memory adds nothing there | Install memory again / Add memory to turns' start order / — | moxi install memory / moxi config set turns start.order --add memory / — |
| sessions, can't be opened / read | — | Memory's session table cannot be opened / read, so which sessions it knows is unknown | — | — |
| links, a module fails to load | — | <Comms / Launcher / Notes> is installed but does not load, so memory works without it; several: Some modules memory links to do not load, so memory works without them | See why <module> does not load (each) | moxi doctor <module> (the first) |
| retention | moxi doctor sessions | A harness may / Some harnesses may delete their transcripts, and a rebuild of the index then drops those sessions | See what sessions' own checks find | moxi doctor sessions |
| recall, none can start | — | The chat recall is on, but none can start, as the detail says | — | — |
| record `ingest`, PartialDamage | exc.fix | An ingest stopped, as the index in use is damaged in part | (fix stays exc.fix, ready-made) | — |
| record `ingest`, index a newer memory wrote | moxi install memory | An ingest stopped, as a newer memory wrote the index | Update memory | moxi install memory |
| record `ingest`, anything else | moxi memory ingest | An ingest stopped before it finished, so recent sessions may not be searchable | Start an ingest again | moxi memory ingest |

**Tests.** `packages/memory/tests` in full at -n 2, at `6dc71ae45` but for one test's
sentence (below): **2233 passed, 6 skipped, 1 failed** in 238 s; the failure was
`test_an_offline_archive_is_skipped_recorded_named_and_listed_whole_once_it_answers`,
which saw two archive folders offline and so the plural sentence; the test was corrected
to it before the commit, and `test_archives.py` then gave 33 passed. The base gave 2212
passed, 6 skipped. Memory has no browser tests (`-m browser` selects none). Each test that
reaches a changed row asserts its `problem`, its whole `fix_words` and its command. The two
changed tests in test_old_sessions.py that hold a lock in another process
(`test_the_doctor_names_no_rebuild_that_would_leave_the_index`,
`test_what_cant_read_the_pointer_names_it_and_no_rebuild`) ran five times at -n 2: 8 passed
each time. `moxi-dev check --only names packages/memory` and `--only lint packages/memory`
pass (sync pass, lint pass, deptry clean), and ruff on the touched files is clean.
`moxi-dev check --static` at `6dc71ae45` passes, in 186.5 s: every step it runs passes (tags,
refs, names, ruff, release, pronouns, machine, times, reads, starts). This is the stage's
one `--static` at its tip; the first builder's last was before its second commit, and its
times fault is gone here.

Changed test files (Windows and macOS owe a run): `test_doctor.py`, `test_old_sessions.py`,
`test_archives.py` and `test_export.py`, all under packages/memory/tests.

**Tests elsewhere that name the timer.** A git grep of every package's tests for
`moxi-memory-ingest` and for the new title finds nothing outside memory. The core's
`packages/moxi/tests/test_choices.py` names the timer's switch by its label, "Hourly
catch-up read", which is the setting's label in settings.toml and is not changed; no test
of another package changes.

**Rows, or variants of a row, that no test reaches:** the index row's "several" sentence
(a rebuild that did not finish beside rows under an older redaction, or beside a first read
held open) and the first read held open alone (`_index` in
`packages/memory/src/moxi_memory/doctor.py`); the ingest row's too-old sessions with an
unreadable index; the export row's own-checkout, push-address and git-couldn't-say kinds
alone in the doctor's own tests (the push-address and not-asked kinds are reached in
test_export.py; own checkout and project refused only through stand-ins in test_doctor.py);
the links row's "Comms" and "Notes" alone; the folders row's cowork or cloud kind; and the
sessions row's two sentences each alone (the test takes either).

## Decisions the design left open

- **Compressed Codex rollouts get no command** (weight: small; forecloses nothing). The old
  fix named `moxi memory ingest`, which no ingest reads them with, as the row's own detail
  says. The row stays `warn`, with the sentence alone.
- **A folder no walk has listed yet** now says that, with `moxi memory ingest`, where it
  had the "make it answer" remedy (weight: small). An archive folder that lists nothing is
  one fault with one remedy, where it also had the "make it answer" one.
- **The pointer that can't be read** gets words where it had no fix (weight: small).
- **`search.missing_index` and `_unreadable` keep their texts.** The doctor reads the case
  of a missing index from the scope and by comparing the returned command with the setup
  constants; `_unreadable` returns a fault where it returned a command. Nothing outside
  doctor.py called `_unreadable`. No change outside doctor.py was needed for the sentences.
- **Rows with a fault and no remedy today:** the setup record that can't be read (its old
  fix was `moxi doctor memory`, the command that shows the row), a check that raised, the
  first read held open, compressed rollouts, a cowork or cloud folder that didn't answer,
  export's project refused, git can't say and address not asked (the next export tries
  again), the session table that can't be opened or read, and the chat recall that can't
  start. Each says only what is wrong.
- **Upgrading memory** has the command `moxi install memory`, which the old fixes named
  (`old_sessions.UPDATE_LINE`).
- **The timer's title** is "Memory catch-up read", beside the switch's label "Hourly
  catch-up read", so a person meets the same words on the install question and on the
  services page (weight: small).

## The cloud session

- **The notes copy:** /home/user/moxi-notes, beside the checkout. 761M on disk, 36,678
  files. I could not tell how long its clone took: it was there before my first command.
  Files read in it: notes/designs/doctor-words/cloud-prompt-dw-b14-build-2.md,
  cloud-brief-dw-b14-build-2.md and b14-build.md whole; sections 1 to 9 of design.md and its
  B14 stage entry; the memory and B14 lines of facts.md and lead-notes.md (by grep); section
  7 of notes/designs/ui-services-facts/design.md. I did not read b25-build.md,
  lead-notes.md's read of it, or verify-b12/b13/b28-…-vb1.md: I worked from the brief's
  summary of their faults and from the first builder's usage rows on this branch. No file
  I was sent to was missing.
- **What this session could not do that a builder on the lead's computer does:**
  - The moxi rounds commands (claim, next, check, merge-target, switch, finish): there is no
    round store here. No switch was added.
  - The test machines: no mini-2 (Windows), no mac-1 (macOS), no moxi remote run.
  - The commit step's `moxi repo rules` and its Commit-Check trailer: there are no repo
    rules here, so the messages are plain and end `[skip ci]`.
  - Skills: commit and module-shaping are not here. I read CONTRIBUTING.md's naming rules
    and ran `moxi-dev check --only names`; the one new public name, `SHORT_SUMMARY`,
    follows the other modules, and the new public constants follow doctor.py's own
    (`CONFIG`, `REINDEX`). The new helper `_Fault` and `_faults_row` stay private to
    doctor.py, as only it uses them.
  - Firefox and WebKit runs, and a render set (memory has no page and no browser tests).
- **Installed or worked around, and what each cost:**
  - `/etc/uv/uv.toml` native-tls, the `checker` user, uv and the CA bundle copied: about 1
    min.
  - tini from apt: about 1 min.
  - Chromium 1243 linked under the 1248 name Playwright asks for: under 1 min (no browser
    test ran: memory has none).
  - A run past the shell's two minutes moves to the background by itself; I waited on each.
- **Times (UTC):** first command 10:04:31, last push (this report) about 10:41. Test and
  check runs took about 21 minutes of the wall time, most of it while I wrote: the base
  baseline (244 s), the first run over the changed rows (221 s), test_doctor and
  test_old_sessions (138 s), the whole suite (238 s), the five repeats (about 140 s),
  `--static` (187 s), lint and names (about 1 min), and short runs.
- **Tokens** (this session's transcript, /root/.claude/projects/-home-user/<session>.jsonl,
  summed once per message id, taken at 10:39 UTC): input_tokens 171,
  cache_read_input_tokens 14,387,431, cache_creation_input_tokens 208,471, output_tokens
  84,493, over 90 requests.

## Hand-in

state: done
left: none
owed: Windows run of memory: on mini-2, in the checkout, `uv run --locked python -m pytest -n 2 packages/memory/tests/test_doctor.py packages/memory/tests/test_old_sessions.py packages/memory/tests/test_archives.py packages/memory/tests/test_export.py`
owed: macOS run of memory: the same command on mac-1
owed: Windows run of usage (the first builder's): on mini-2, `uv run --locked python -m pytest -n 2 packages/usage/tests/test_doctor.py packages/usage/tests/test_notices.py packages/usage/tests/test_cli_access.py packages/usage/tests/test_signin.py packages/usage/tests/test_ceiling.py packages/usage/tests/test_index_cloud.py`
owed: macOS run of usage: the same command on mac-1
owed: Firefox and WebKit browser runs of usage (the first builder's): `uv run --locked python -m pytest -n 2 -m browser packages/usage/tests` with each of those browsers
owed: the render step at the tip, and `moxi rounds check moxi/doctor-words B14 --wait` from the lead or the queue

Both slices of B14 are built: S1 (usage) in `a021e112f` and `771279e72` on the first
builder's branch, which this branch carries, and S2 (memory) in `6dc71ae45`. memory's whole
suite is green with the one sentence corrected (2233 passed, 6 skipped before it; 33 of 33 in
the file after it), and `moxi-dev check --static` passes at `6dc71ae45`. The removal of
memory's waiting list is in the notes commit `533bb25e3`, not in the code commit, so the
contract check is red at `533bb25e3` alone. The stage names a builder's finish: I hand in
and do not finish; the lead queues it. No deploy step.
