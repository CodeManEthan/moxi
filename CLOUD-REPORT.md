# B12 notes doctor rows

## Slice 1: the whole stage

Commit `4156b6929be4e55870e98a290d91f20bbb23ce89` on `claude/cloud-build-dw-b12`, from base `5194f7fe8d5a109912af94e7653d90a2f95b13c0`. One package, `packages/notes`, 11 paths.

### What was built

- Every `warn` and `fail` row of `doctor.py` carries a sentence (`problem`) and its remedy in parts (`fix_words`, and `fix_command` where one command runs safely alone). The five `doctor.record()` calls in `export.py`, `land.py` and `snapshot.py` carry the same.
- `module.py`: `SHORT_SUMMARY = "session notes and snapshots of the notes repo"` (45 characters), `ANNOUNCES = 6`, and the snapshot timer's `title` ("Notes snapshot timer") and `purpose` ("Commits a snapshot of your notes outside agent sessions, and with exports set up also exports them and lands cloud sessions' notes."). A timer has no `needed_by`. A test holds that the timer's digest is the same with and without the words.
- `tests/rows-pending.txt` is removed: all four files pass contract check 10.
- `CHANGELOG.md`: one bullet at the top of Unreleased.
- Each row's name, state, order and `detail` are as before. `ok` and `off` rows are untouched (the `off` rows keep `SETUP` as their `fix`). `exports.py`'s own `Row` is untouched. No page file changed, so no render test. No switch, migration or deploy step.

### Row ledger

`none` means the field is absent. `setup` is `moxi notes setup`; `config` is `moxi config notes`. Line numbers are in `packages/notes/src/moxi_notes/` at the commit.

| Row or record (file:line) | Old remedy | Problem | Words | Command |
| --- | --- | --- | --- | --- |
| root, fail: settings unreadable (doctor.py:67) | `moxi config notes` | Notes' settings cannot be read | Show notes' settings to find what is wrong, then correct it | config |
| root, fail: git registrations unreadable (doctor.py:75) | none | Git could not say whether notes looks after the notes folder, so it does nothing there | Mend what the error names in the folder's .git, so that git can read its config there | none |
| root, warn: setup never ran (doctor.py:105) | `moxi install notes` | Notes' setup has not run here, so the notes folder is not made yet | Install notes, which runs its setup and makes the folder | `moxi install notes` |
| root, fail: folder missing (doctor.py:112) | `make it, or set another with moxi config set notes root PATH; then moxi notes setup` | The notes folder is missing | Make the folder again, or set another with moxi config set notes root PATH, then run moxi notes setup | none |
| root, warn: no git repo (doctor.py:117) | setup | The notes folder is not a git repo, so nothing snapshots it and no secret check guards it | Run notes' setup, which makes the folder a git repo and sets up both | setup |
| root, warn: inside another repo (doctor.py:126) | `set root to that top, or make the notes a repo of their own; then moxi notes setup` | The notes folder is inside another git repo, so nothing snapshots it and no secret check guards it | Set root to that repo's top with moxi config set notes root PATH, or make the notes folder a repo of its own, then run moxi notes setup | none |
| snapshot, warn: saved spec unreadable (doctor.py:150) | setup | The snapshot's settings saved in the notes repo cannot be read | Run notes' setup, which saves them again from notes' settings | setup |
| snapshot, warn: none saved (doctor.py:157) | setup | The snapshot's settings are not saved in the notes repo yet, so repo's commit command cannot run it | Run notes' setup, which saves them from notes' settings | setup |
| snapshot, warn: saved differs (doctor.py:164) | setup | The snapshot's settings saved in the notes repo differ from notes' settings | Run notes' setup, which saves the current ones, or wait for the next snapshot notes starts, which does the same | setup |
| gates, fail: pieces unreadable (doctor.py:187) | setup | Notes could not read the notes repo's git hook pieces, so it cannot tell whether secret checks run | Run notes' setup, which registers both secret checks again and says what stops it | setup |
| gates, fail: one piece missing or disabled (doctor.py:203) | setup | A secret check of the notes repo is missing or off, so a secret can reach a commit or a push | Run notes' setup, which registers both secret checks and turns them on | setup |
| gates, fail: both pieces (doctor.py:203) | setup | Both secret checks of the notes repo are missing or off, so a secret can reach a commit or a push | same | setup |
| filter, warn: leftovers under leave-out (doctor.py:251) | setup | Parts of the redacting filter are left in the notes repo, though notes is set to leave files out | Run notes' setup, which removes them | setup |
| filter, fail: driver or attribute missing (doctor.py:264) | setup | Notes is set to redact, but part of its git filter is missing, so files with a secret are left out | Run notes' setup, which puts the filter in place | setup |
| filter, fail: interpreter gone (doctor.py:274) | setup | The Python that notes' redacting filter runs with is gone, so nothing is redacted | Run notes' setup, which writes the filter for the Python Moxi runs on now | setup |
| filter, warn: required (doctor.py:282) | setup | The notes repo's redacting filter is marked required, so one file it fails on stops every snapshot | Run notes' setup, which takes the required mark off | setup |
| filter, warn: another interpreter (doctor.py:289) | setup | The notes repo's redacting filter was set up for another Python than the one Moxi runs on now | Run notes' setup, which writes it for this one | setup |
| allowlist, fail: a file can't be read (doctor.py:326) | none | An allowlist of the notes repo cannot be read, so no allowance applies until it is corrected | Correct or remove the line the error names in that file | none |
| allowlist, fail: a private file in a git dir not named .git (doctor.py:326) | none | The notes repo's private allowlist is where secrets will not read it, so no allowance applies | Move `<the private file>` away, so that the public allowlist applies again, or keep the notes in a repo whose git data is in its own .git folder, where a private one is read | none |
| allowlist, warn: private file at the root (doctor.py:328) | `move its lines to <private path>` | A private allowlist in the notes folder itself is never read, and a snapshot would commit it | Move its lines to `<private path>`, then remove it | none |
| topics, warn: projects won't load (doctor.py:345) | none | The projects module is installed but notes cannot use it, so the topics' folders are not checked | See why projects will not load | `moxi doctor projects` |
| topics, warn: projects' store unreadable (doctor.py:354) | none | Notes could not read the list of projects, so the topics' folders are not checked | none; projects' own `Unreadable.fix` is the row's `fix` when it has one | none |
| topics, warn: folder missing (doctor.py:362) | `make each folder, or moxi projects remove KEY then moxi projects add KEY --kind topic --create` | The folder of a topic is missing. Several: The folders of some topics are missing | Make each folder again, or take the topic off with moxi projects remove KEY and add it anew with moxi projects add KEY --kind topic --create | none |
| topics, warn: a .git inside (doctor.py:369) | `move the notes out of that repo, or remove its .git` | The folder of a topic holds a git repo of its own, so no snapshot takes its files. Several: The folders of some topics hold git repos of their own, so no snapshot takes their files | Move the notes out of that repo, or remove its .git | none |
| exports, fail: table unreadable (doctor.py:403) | `moxi config notes` | Notes' table of exports cannot be read, so no notes folder is exported | Show notes' settings to find what is wrong in the exports table, then correct it | config |
| exports, fail: a row has a problem (doctor.py:466) | `moxi notes export list` | An export cannot run as it is set up. Several rows: Some exports cannot run as they are set up | List the exports with what is wrong with each | `moxi notes export list` |
| exports, warn: history (doctor.py:472) | `HISTORY_FIX`, then each other warning's command, joined with `; ` | Files that an export took out still stay in the history of its remote | Make a new empty private repo, clone it, point the row's clone at it, export, then delete the old repo. Each other warning follows as `; also run <its command> to <its words>` | none |
| exports, warn: items wait (doctor.py:478) | `moxi notes export waiting` | Notes from cloud sessions wait for you to look at them | List what landing wrote or left for you to look at | `moxi notes export waiting` |
| exports, warn: last landing failed (doctor.py:478) | `moxi notes export land NAME` | The last landing of notes from cloud sessions did not succeed | See what landing NAME would do, then run it again with --apply to land | `moxi notes export land NAME` (the row's name) |
| exports, warn: auto-land with the timer off (doctor.py:478) | `moxi config set notes snapshot.timer true` | Notes from cloud sessions land only while a session runs here, because the snapshot timer is off | Turn the snapshot timer on | `moxi config set notes snapshot.timer true` |
| record `export.NAME`, refused (export.py:1194) | `moxi notes export NAME` | Notes refused to export a notes folder after a snapshot, so its copy is behind | Run the export by hand, which says what stops it | `moxi notes export NAME` |
| record `export.NAME`, failed (export.py:1194) | same | The export of a notes folder after a snapshot failed, so its copy is behind | same | same |
| record `land.NAME`, landing failed (land.py:1099, from 903) | `moxi notes export land NAME` | Landing the notes that cloud sessions pushed failed | See what landing would do, then run it again with --apply to land | `moxi notes export land NAME` |
| record `land.NAME`, branches not fetched (land.py:1099, from 972) | same | Notes could not fetch some branches that cloud sessions pushed, so their notes have not landed | same | same |
| record `snapshot`, settings unreadable (snapshot.py:55) | `moxi config notes` | A snapshot of the notes could not start, because notes' settings cannot be read | Show notes' settings to find what is wrong, then correct it | config |
| record `snapshot`, spec not saved (snapshot.py:78) | setup | A snapshot of the notes could not start, because its settings could not be saved in the notes repo | Run notes' setup, which saves them and says what stops it | setup |
| record `settle`, lock or index held (snapshot.py:228) | `moxi notes snapshot` | The notes repo stayed locked for 5 minutes, so the last edits of ended sessions are not committed | Run a snapshot by hand, which commits what waits | `moxi notes snapshot` |
| record `settle`, push held (snapshot.py:228) | same | The notes repo stayed locked for 5 minutes, so a snapshot's push has not gone out yet | Run a snapshot by hand, which pushes what waits | same |

When the exports row warns for several reasons without history, the sentence and the command are those of the first warning in the detail's order, and the words go on with `; also run <command> to <words>` for each other one. The longest fixed sentence is 99 characters.

### Coverage

Every `Row(...)` call that can warn or fail and every `record()` has a test that asserts its sentence, its whole words and its command. These branches of a sentence or of the words have no assertion of their own:

- `doctor.py:369`, several topic folders with a `.git`: the plural sentence. One folder is asserted.
- `doctor.py:466`, several export rows with a problem: `Some exports cannot run as they are set up`. One row is asserted.
- `doctor.py:478`, items waiting together with a failed landing on a row without history: the `; also run ...` tail for the landing. Waiting with the timer is asserted, and the landing's tail is asserted after history.
- `doctor.py:326`, an allowlist file the system refuses to open (`OSError`): the same sentence and words as a line that can't be parsed, which is asserted.
- `snapshot.py:228`: both settle records are asserted through `Real().give_up` with each text; no test holds the repo's lock for the real five minutes (the steps are tested with stand-in operations in `test_settle.py`, unchanged).

Rows that no test reached before and now have one: root no-repo and inside-a-repo, snapshot spec unreadable, gates unreadable, both topics rows that had no fix, the unreadable exports table, the timer-only exports warning, the failed (not refused) export record, the spec-not-saved record, both settle records.

### Decisions

The design left no choice open for this stage. These are the calls made while applying sections 2 and 3. None changes when a row warns or fails, and none forecloses a later stage.

- **Words added where the row had no remedy, minor.** Git registrations unreadable, both allowlist failures and projects-won't-load had no fix. Each now has words that follow from the code: the allowlist ones from secrets' rule that a private file is read only inside a folder named `.git` and that a missing private file refuses nothing. Projects-won't-load gets `moxi doctor projects`, as loadout's row does with `moxi doctor`.
- **Two allowlist faults, two sentences, minor.** The place sentence is used only when the git dir is not a `.git` folder and the private file exists there, which is when secrets refuses on the place. With no file there, a failure is a line or file that can't be read, and says so, though `detail` still adds its line about the git dir as before.
- **Projects' store unreadable, minor.** `Unreadable.fix` of projects is handed on as `fix` beside the sentence (a ready-made fix of another package); it is None when projects gives none.
- **Landing's command is a dry run, minor.** `moxi notes export land NAME` changes nothing without `--apply`, so it stays the command, and the words say to run it again with `--apply`. That holds for the exports row and for the `land.NAME` record.
- **Missing folder and nested folder: no command, minor.** Their first step is to make a folder or to fill in a path, so the whole remedy is words.
- **Stray private file: "then remove it" added, minor.** The row warns while the file exists, so moving its lines alone would not clear it.
- **Several exports warnings: the first is the sentence and the command, minor.** As the turns stage did for several faults at once; `detail` names them all. With history first there is no command, since its first step is not one.
- **Gates: one or both, minor.** The sentence says "A secret check" or "Both secret checks" by how many of the two pieces are wrong.
- **`_leave_record` in `land.py` takes `problem` by keyword with no default,** so each caller says which fault it is (contract check 10, rule 5).
- **`SHOWN_ON` is not written here.** Section 6 of the design has notes say `its snapshot shows` on repo's page, and neither notes nor publishing announces it at the base. The entry for B12, the note and the done line name the rows, the short line and the timer's words only, so it is left out and named here for the lead.
- **Without the skills:** module-shaping and the commit skill are not in this place. The public surface added is three announcement keys the core already defines (`SHORT_SUMMARY`, and `title` and `purpose` in `TIMERS`) and the raised `ANNOUNCES`; names follow CONTRIBUTING.md. The commit carries no `Commit-Check` trailer, since `moxi repo rules` was not run.

### Tests and checks

Linux, in this sandbox, from the repository's root, as the non-root user, one pytest at a time at `-n 2`, no `--basetemp`.

- Base, before the change (`uv run --locked python -m pytest packages/notes -q -n 2`): 1137 passed, 8 skipped, 227 s. It was started before the first edit; the tree was being edited while it ran, and nothing failed.
- With the change, the whole default suite of notes: 1149 passed, 8 skipped, 233 s.
- Slow suite (`-o addopts= -m 'slow and not browser and not live and not build'`): 1 passed, 33 s.
- The four changed test files and `test_contract.py`, five times under `-n 2`: 140 passed, 1 skipped, each time (13 to 20 s).
- After those runs one test's import was changed (`moxi_projects` through `moxi.modules.load`, for the import rule); `tests/test_doctor.py` then ran again alone: 37 passed. The whole suite was not run again for that one line.
- notes has no browser tests and no page, so nothing ran in Chromium.
- `moxi-dev check --only names packages/notes`: exit 0. `ruff check packages/notes`: all checks passed.
- `moxi-dev check --static`: exit 0 (`tags pass | refs pass | names pass | ruff pass | release pass | pronouns pass | machine pass | times pass | reads pass | starts pass`), 174.9 s. It ran on the tree before the commit and printed `packages: none`.
- `moxi-dev check --only lint packages/notes`: 5 contracts kept, deptry clean, `lint pass`. Its first run failed on the test import named above; that was fixed before the commit.
- No red test at the base or at the tip.

### Changed test files (for Windows and macOS)

- `packages/notes/tests/test_doctor.py`
- `packages/notes/tests/test_export_after_snapshot.py`
- `packages/notes/tests/test_export_land.py`
- `packages/notes/tests/test_snapshot.py`

Many tests of `test_doctor.py` are marked to skip on Windows (git hooks through POSIX sh).

### What a next slice must know

There is none: the stage is one slice. `HISTORY_FIX` keeps its lower-case text, which the row capitalizes. sessions (B28) shares no file with this.

### Deploy

No switch, migration or manual step.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout: 720M, 34,433 files outside `.git` (34,466 with it). It was cloned before the session's first command, so its clone time can't be told. Files read, all under `notes/designs/`:

- `doctor-words/cloud-prompt-b12.md`, `brief-b12-build-1.md`, `base-b12-1.md`, `note-b12.md`, `slices-b12.txt`, `design.md` (whole), `b25-build.md` (to the end of its fix pass's first part)
- `doctor-words/b12-commission.txt` (first 30 lines), `lead-notes.md` (its headings, lines 67 to 132 and 239 to 243, and its lines naming B12), `lead-notes-later-stages.md`, `facts.md` and `b2-build.md` (searched for notes, B12 and `SHOWN_ON` only)
- `ui-services-facts/design.md` (section 7)

No file the brief, the note or the design sent to was missing.

**What this session could not do.**

- The rounds commands (claim, next, check, merge-target, finish, switch): none run; no switch was added, so none is recorded.
- The test machines: no Windows or macOS run; owed below.
- The commit step: no `moxi repo rules`, so no `Commit-Check` trailer; the commit is under this place's identity.
- Skills: module-shaping and commit were not here; CONTRIBUTING.md was read instead.
- main was not merged into the branch.

**Installed or worked around.**

- uv's `native-tls`, the `checker` user, copies of uv and the CA bundle, `safe.directory`, tini from apt: 13 s together.
- Each run after a `chown` of the checkout rebuilt the 29 workspace packages: a few seconds a run.
- Chromium was found at `/opt/pw-browsers/chromium-1243` and not linked, since notes has no browser test.
- `moxi-dev check --static` refuses `--base`; it was run without it, against the local `main`: one lost run, under a minute.

**Times (UTC).** First command 06:42:02. Push of the build commit 07:06:23; the report's push follows it by a few minutes and is the last. Of about 27 minutes, test and check runs took about 17, the base run among them, which ran while the rows were being written.

**Tokens** (this session's transcript under `/root/.claude/projects/`, each assistant message id once, taken at 07:06:34Z, before this report was written): input 108; cache read 8,507,631; cache creation 197,493; output 53,911; requests 57.

## Hand-in

state: done
left: none
owed: Windows run of the four changed notes test files, default and slow, on mini-2 from `packages/notes`: `& $timebound -s INT -k 30 300 uv run --locked pytest -q -n 2 -p no:cacheprovider tests/test_doctor.py tests/test_export_after_snapshot.py tests/test_export_land.py tests/test_snapshot.py` and the same with `-o addopts= -m "slow and not browser and not live and not build"`
owed: macOS run of the same files on mac-1 from `packages/notes`: `env -u MOXI_USAGE_STATE_HOME -u CLAUDE_CONFIG_DIR PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring timeout -s INT -k 30 300 uv run --locked pytest -q -n 2 -p no:cacheprovider tests/test_doctor.py tests/test_export_after_snapshot.py tests/test_export_land.py tests/test_snapshot.py` and the same with `-o addopts= -m 'slow and not browser and not live and not build'`
owed: the cloud check of the tip (`moxi rounds check moxi/doctor-words B12 --wait`), main merged into the branch, and the finish, all by the lead or the queue

The stage is in one commit, `4156b6929be4e55870e98a290d91f20bbb23ce89`, on `claude/cloud-build-dw-b12`, with this report in the commit after it. The whole notes suite, the slow suite, names, ruff, the static check and lint pass on Linux. The builder does not finish: the lead queues the check and the finish. `SHOWN_ON` for notes is not part of this stage and is not written; see the decisions.
