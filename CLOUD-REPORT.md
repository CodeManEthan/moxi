# B20 directories and machines doctor rows

## Slice 1: B20, the whole stage

Commit `1dd5a5bcb` on `claude/cloud-build-dw-b20`, from base
`0ea338773ce6fd3e396a292be76bc690f43bc0fe`. No main was merged in (no `moxi rounds merge-target` here).

Every warning and failing row of directories and machines now opens with a sentence (`problem`)
and gives its remedy as `fix_words`, plus a `fix_command` only where one command runs as it
stands and leaves nothing worse. Every command is a list of words from the start and goes
through the core's `pasted_line`. `SHORT_SUMMARY` is `named folders for every project, such
as media` (46 characters) for directories and `your machines and how to reach each over ssh`
(44) for machines. Each timer has a `title` and a `purpose`: directories' `backup` is
`Directory backups`, and machines' `watch` is `Machine watch`. Both modules now announce 6. Both
`tests/rows-pending.txt` lists were emptied, so the files are gone. `detail`, each row's name,
state and order, and when a row warns or fails are all unchanged. So are the texts that
`moxi directories backup` and `moxi machines check` print. `backup.new_root_fix` now builds its
command with `pasted_line`, which gives the same text for a kind's name.

I ran `git grep` once over both packages for `Row(` and `doctor.record(` outside `doctor.py`.
It found only the one record in `backup._failed`.

Files: directories' `doctor.py`, `backup.py`, `module.py`, `CHANGELOG.md`, `tests/test_doctor.py`,
`tests/test_backup.py`, `tests/test_first_run.py`, `tests/test_archives.py` and the removed
`tests/rows-pending.txt`; machines' `doctor.py`, `module.py`, `CHANGELOG.md`,
`tests/test_doctor.py` and the removed `tests/rows-pending.txt`. Two more test files were needed
than the note planned: `test_first_run.py` and `test_archives.py` reach changed rows (the new
root, the marker record, held kinds and offline archives). machines' `probe.py` and
`tests/test_start.py` are untouched.

### Row ledger

`none` means the field is absent. KIND stands for the kind's name, which the row writes in.
ROOT, FILE (the kinds file) and NEW are paths the row writes into its words. `{flag}` is
`pasted_line(["moxi","directories","backup",KIND,"--new-root"])`.

**directories, `doctor.py`**

| Row, state | Old remedy | Problem | Words | Command |
|---|---|---|---|---|
| `kinds`, file can't be read | `{exc.fix}; moxi config directories shows the rows` | The directory kinds file cannot be used, so no kind is read from it | none: `exc.fix` stays as `fix` | none |
| `kinds`, one clash | move the root, or unset one of the two settings, with moxi config set directories or in FILE | The directory kinds file holds a clash that setting a kind would have refused | For the clash, move the root, or unset one of the two settings, with moxi config set directories or in the kinds file at FILE | none |
| `kinds`, several | same | … holds clashes that … | For each clash, … | none |
| `KIND: held`, one / several | fix the clash with moxi config set directories, or in FILE | This directory kind is not used, because of a clash / clashes in its settings | Mend the clash / each clash with moxi config set directories, or in the kinds file at FILE | none |
| `KIND: export` | moxi config set directories kinds.KIND.export false | Export is on for this directory kind, but nothing exports a kind yet | Turn export off for this kind | `moxi config set directories kinds.KIND.export false` |
| `KIND: backup`, no command | set a command …, or … backed_up_elsewhere true | No backup command is set, so this directory kind is not backed up | Set a command with moxi config set directories kinds.KIND.backup '["PROGRAM", "ARG", "{root}"]', or, when you back the root up some other way, with moxi config set directories kinds.KIND.backed_up_elsewhere true | none (PROGRAM to fill in) |
| backup, program not found | give its absolute path in kinds.KIND.backup | The backup program is not found here, so a backup of this kind cannot run | Install the program, or give its absolute path as the first word of kinds.KIND.backup | none |
| backup, state file unreadable | moxi directories backup KIND, which says … asks first, then writes a fresh state file | The record of the last backup cannot be read, so passes run nothing | Back it up by hand, which first shows what it will back up and asks, then writes a fresh record before it runs the command | `moxi directories backup KIND` |
| backup, root gone (marker recorded) | mount the disk that holds it; if you removed it on purpose, make the folder and `new_root_fix` | The root folder that was backed up is missing, perhaps on a disk not mounted, so passes run nothing | Mount the disk that holds the root, or, if you removed it on purpose, make the folder and back it up as it is now, so that a command that deletes at the destination (such as rclone sync) leaves only its files there: {flag} | none |
| backup, root lacks its marker | `backup.marker_fix` | The root folder is not the folder last backed up, perhaps a disk not mounted, so passes run nothing (`backup.MARKER_PROBLEM`) | `backup.marker_words`: Mount the disk that holds the root, or, if this folder is the root now, back it up as it is now, so that … leaves only its files there: {flag} | none |
| backup, no backup worked yet | moxi directories backup KIND | No backup of this directory kind has worked here yet, so passes run nothing until one by hand | Back it up by hand, which first shows what it will back up and asks | `moxi directories backup KIND` |
| backup, new root | same | The root changed after the last backup, so passes run nothing until one by hand | same | same |
| backup, changed command | same | The backup command changed after the last backup, and the new command has not run yet | Run the new command now | same |
| backup, root taken without a marker, now gone (new branch, same detail) | same | The root folder that was backed up is missing, so passes have nothing to back up | Mount the disk that holds the root, or, if its files are in another folder now, make that folder the root with moxi config set directories kinds.KIND.root FOLDER | none |
| backup, changes since | same | Changes since the last backup are not backed up yet | Back them up now | `moxi directories backup KIND` |
| `KIND: outside root`, one project folder | move the files under ROOT and run moxi projects set KEY --no-dir KIND | A project folder of this kind is outside its root, so it is not backed up / it misses its backup and cap / it is not counted in its cap / a backup of the root made outside Moxi misses it | Move the project folder's files under ROOT, then run moxi projects set KEY --no-dir KIND with that project's key | none (KEY) |
| outside root, several project folders | same | Project folders of this kind are outside its root, so they … | Move each project folder's files under ROOT, then run … with each project's key | none |
| outside root, old root only | move the old root's files into ROOT | The old root of this kind still holds files, so they are not backed up | Move the old root's files into ROOT | none |
| outside root, both | the two joined with `; ` | Project folders and an old root hold files outside this kind's root, so they … | the project words; also move the old root's files into ROOT | none |
| outside root, either beside a projects warning | (no word of it) | as above | as above; also see why projects could not be read with moxi doctor projects | none |
| outside root, projects warning alone | moxi doctor projects | Projects could not be read, so a project folder outside this kind's root would go unnamed | See why projects could not be read | `moxi doctor projects` |
| `KIND: names`, one / several | rename them in your file manager | A file name / Some file names under this kind's root is / are not valid Unicode, which a backup program can skip or refuse | Rename it / them in your file manager | none |
| `KIND: archives`, one / several offline | mount the folder, or remove it from kinds.KIND.archives | An archive folder / Some archive folders of this kind did not answer, so it was / they were not read | Mount the folder, or remove it from kinds.KIND.archives / Mount each folder, or remove each one you no longer use from kinds.KIND.archives | none |
| `KIND: size`, past the cap | move or remove files under ROOT, or raise the cap: moxi config set … cap_mib MIB | This directory kind holds more than its size cap | Move or remove files under ROOT, or raise the cap with moxi config set directories kinds.KIND.cap_mib MIB | none (MIB) |
| `backup timer`, config can't be read | `exc.fix` | The directories settings cannot be read, so the backup timer's switch is not known | none: `exc.fix` stays as `fix` | none |

**directories, `backup.py`: the record `backup.KIND` in `_failed`.** Its key, and when it is written and
cleared, are unchanged. `_failed` now takes `problem` and `fix_words` with no default, and
`fix_command` optionally, from each caller.

| Caller | Old fix | Problem | Words | Command |
|---|---|---|---|---|
| a pass refusing a root that lacks its marker | `marker_fix(kind)` | `MARKER_PROBLEM` (above) | `marker_words(kind)` | none |
| a failed run (exit, deadline, program not found) | `moxi directories backup KIND` (the fallback) | The last backup run of this directory kind failed | Mend what the reason names, then back it up again by hand | `moxi directories backup KIND` |

**machines, `doctor.py`**

| Row, state | Old remedy | Problem | Words | Command |
|---|---|---|---|---|
| any check that raises (`fail`) | none | This check of machines stopped with an error, so what it looks at is not known | none | none |
| `ssh client`, one machine | `probe.client_fix(m)` | The ssh client that a recorded machine is reached with is not found on this computer | Install OpenSSH's client (on Windows: Install the OpenSSH Client optional feature (Settings, Optional features)), or point the machine the detail names at a client that is here with moxi machines set NAME --ssh PATH | none |
| `ssh client`, several | the fixes joined with `; ` | The ssh clients that some recorded machines are reached with are not found on this computer | the same install words, or point each machine the detail names at a client that is here with moxi machines set NAME --ssh PATH | none |
| `start line`, turns broken | moxi doctor turns | Turns cannot be loaded, so no session's start names your machines | See what is wrong with turns | `moxi doctor turns` |
| `start line`, registration doesn't load or holds no start row | moxi install machines | Turns finds no start line of machines, so no session's start names your machines | Install machines again, which registers its start line with turns again | `moxi install machines` |
| `start line`, another skip | none | Turns skips machines at the start, so no session's start names your machines | none | none |
| `start line`, older turns, not on the list | moxi config set turns start.order --add machines | Machines is not on turns' start list, so no session's start names your machines | Add machines to turns' start list | `moxi config set turns start.order --add machines` |

### Decisions

None of these changes when a row warns, and none forecloses a later stage.

- **The backup row's commands (minor).** I read `by_hand` and the backup verb for each state. A
  state file that can't be read, no backup that worked, and a new root all go through
  `new_root_notice`. There the command shows the folder and asks `[y/N]` at a terminal. Anywhere
  else it stops with exit 3. So the command is safe alone and is the row's `fix_command`, and the
  words say that it asks first. A changed command and changes since the last backup are runs on a
  root known to be the last one taken, so the command is `fix_command` there too. A root that is
  gone, or that lacks its marker, keeps `--new-root` inside the words, after what it does, with no
  command. That is the order of `marker_fix` and `new_root_fix`.
- **A new state was split out of "changes since" (minor).** The old code took a root that was
  taken without a marker and is now gone (`found is None`) as "changes since". Its detail stays.
  It now gets a sentence of its own, with no command: a run by hand on that state skips, because
  the root doesn't exist. Its words don't say to make the folder. A root taken with no marker
  counts as known, so a new empty folder there would be backed up as it is.
- **How the ready-made fixes were divided (minor).** `kinds` with a file that can't be read used
  to append `; moxi config directories shows the rows` to `exc.fix`. The fix is now `exc.fix`
  whole, beside the sentence. That pointer is the one thing dropped. It named no remedy, only a
  view of the same file. Contract check 3 refuses text of the row's own beside a ready-made `fix`.
  B25 dropped loadout's `moxi config loadout` pointer the same way, and the lead accepted that.
  The `backup timer` row already gave `exc.fix` alone.
- **The ssh client's words (minor).** `probe.client_fix` is the package's own. For `moxi
  machines check` it stays as it was, and the row gives it in parts. The words come from
  `_client_words` in `doctor.py`, picked by `sys.platform`. The machine's name becomes NAME, so
  the name stays in the detail. A test holds their start to `client_fix`'s start on win32,
  linux and darwin. `probe.py` is unchanged.
- **Rows with no remedy (minor).** A check that raises gives no remedy. Its error could be
  anything, and running the check again would not mend it. A start-line skip for any reason but
  the two an install mends also gives none. turns' other reasons (listed twice, not installed, a
  per-launch skip) have no single true remedy. The plan's reason stays in the detail.
- **The timers' words and the schema (minor).** Schemas 2 to 5 gate only daemon and timer keys
  that neither package uses (a switch-form start, a timer's `stop`, a daemon's `slice`,
  `stop_command`), so raising `ANNOUNCES` from 1 to 6 asks nothing else. A test in each
  package's `test_doctor.py` holds `units.digest` of the timer equal with and without the words,
  and checks that the module loads.
- **The outside-root sentence is built at run time (minor).** It is made from fixed pieces by
  the number of project folders, whether an old root is there, and what the kind has (a command,
  a cap, backed up elsewhere). The longest form is 97 characters.

### Coverage

Each changed row's tests assert its `problem`, its whole `fix_words` and its command, including
both the one-fault and several-fault forms. These are not reached by any test:

- `packages/directories/src/moxi_directories/doctor.py:284`, the outside-root words' last part,
  "also see why projects could not be read with moxi doctor projects", given when project
  folders or an old root sit beside a projects warning. Each half is asserted on its own.
- `doctor.py:297-316`, `_outside_problem`: the several-folder and both-together forms are
  asserted only for a kind running a command. The one-folder form is asserted for all four
  kinds of what is missed. The same branch builds every form.

No command names a path, so none needs a test with a space or a backslash. Paths appear only in
words (ROOT, FILE), and words are not quoted.

### Other packages' tests

I ran `git grep` over every package's tests and web files for the two timers by their present
names (`backup`, `watch`, `moxi-directories-backup`, `moxi-machines-watch`, their doc lines, and
`directories`/`machines` paired with them). It found nothing outside the two packages. The
matches on `"watch"` were cache's and browsers' own units. No test elsewhere follows the new
titles, so none was changed.

### Test runs

Linux (this sandbox), one pytest at a time, `-n 2`, from the repository's root:

- Base `0ea3387`: directories 245 passed, 4 skipped; machines 194 passed.
- Slice `1dd5a5bcb`: directories 251 passed, 4 skipped (7.4 s); machines 199 passed (17.2 s).
- `moxi-dev check --only names`: passed. `ruff check packages/directories packages/machines`:
  passed.
- `moxi-dev check --static`: passed (`tags`, `refs`, `names`, `ruff`, `release`, `pronouns`, `machine`, `times`, `reads` and `starts` all pass; 184.7 s).
- `uv run --locked moxi-dev check --only lint`: every touched package passes, directories
  and machines included. It exits 1 on one finding in moxi-dev, a package this branch doesn't
  touch: `packages/moxi-dev/tests/test_kit.py:960: DEP001 '_wmi' imported but missing from the
  dependency definitions`. `_wmi` is a Windows-only standard module, and deptry on Linux doesn't
  know it. `packages/moxi-dev` is byte-for-byte the same as at base `0ea3387` (`git diff`
  empty), and lint reads only that package's files there, so the finding is red at the base as
  well. I didn't run the lint at the base. Not mended: it is outside this stage's two packages.

Neither package has browser tests, and no page file changed, so this stage adds no render
test. No test I added or changed waits on time, a process or a socket, so no five-repeat runs
are owed.

### Native test files (Windows, macOS)

- `packages/directories/tests/test_doctor.py`
- `packages/directories/tests/test_backup.py`
- `packages/directories/tests/test_first_run.py`
- `packages/directories/tests/test_archives.py`
- `packages/machines/tests/test_doctor.py`

### Deploy

No switch, migration or deploy step.

## The cloud session

- **The notes copy:** at `/home/user/moxi-notes`, beside the checkout. 760M, 36,601 files
  (`git ls-files` and `find` agree). It was cloned before my first command, so I can't tell
  how long the clone took. Files I read: `notes/designs/doctor-words/cloud-prompt-b20.md`,
  `brief-b20-build-1.md`, `base-b20-1.md` (its commission and the design it quotes, compared
  with the brief), `note-b20.md`, `slices-b20.txt`, `design.md` (sections 1 to 9 and the B20
  stage entry), `b25-build.md`, parts of `lead-notes.md` (the B9/B25 split and the B25 lead
  read), the findings of `verify-b12-dw-b12-vb1.md`, `verify-b13-dw-b13-vb1.md` and
  `verify-b28-dw-b28-vb1.md`, and section 7 of `../ui-services-facts/design.md`. Every file I
  was sent to was there. I didn't open `facts.md`, because the note quotes both short lines from
  it. The module-shaping skill isn't here; I read CONTRIBUTING.md in its place.
- **What this session could not do that a builder on the lead's computer does:**
  - the rounds commands (claim, next, check, merge-target, finish, switch);
  - runs on mini-2 (Windows) and mac-1 (macOS);
  - `moxi repo rules` and its Commit-Check trailer. Commits carry no trailers and end with
    `[skip ci]`;
  - the commit and module-shaping skills. I read CONTRIBUTING.md instead: sorted lists, names,
    noqa marks, and comments saying what the code does now.
- **What I installed or worked around:** uv's native-tls setting and the checker user, about
  1 minute. tini through apt, about 1 minute in the background. Chromium wasn't needed, since
  neither package has browser tests.
- **Times (UTC, 2026-12-30):** first command 09:18:00. Last push: this report's commit, about 09:38. Test
  and check runs took about 9 minutes of the about 20 minutes to the report (baseline 0.5 min, suites about 2 min, names 1 min, static and lint about 4 min, ruff 0.5 min) of the wall time.
- **My token count**, taken at 09:37 UTC from
  `/root/.claude/projects/-home-user/<session>.jsonl`, summed once per message id:
  input_tokens 195, cache_read_input_tokens 14,766,902, cache_creation_input_tokens 191,947, output_tokens 67,803, 103 requests.

## Hand-in

state: done
left: none
owed: Windows and macOS runs of the five changed test files (commands below); Firefox and WebKit runs are not owed (no browser tests); the lead's cloud check (`moxi rounds check moxi/doctor-words B20 --wait`) and the finish

The slice is `1dd5a5bcb` on `claude/cloud-build-dw-b20`. The directories and machines suites
pass on Linux, as do names, ruff and static. Lint passes for both packages; its one finding is
in moxi-dev, which is unchanged since the base (see Test runs). The commands owed elsewhere,
run from the repository's root in an isolated checkout:

```sh
env -u MOXI_USAGE_STATE_HOME -u CLAUDE_CONFIG_DIR PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring timeout -s INT -k 30 300 uv run --locked python -m pytest -q -n 2 -p no:cacheprovider packages/directories/tests/test_doctor.py packages/directories/tests/test_backup.py packages/directories/tests/test_first_run.py packages/directories/tests/test_archives.py
env -u MOXI_USAGE_STATE_HOME -u CLAUDE_CONFIG_DIR PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring timeout -s INT -k 30 300 uv run --locked python -m pytest -q -n 2 -p no:cacheprovider packages/machines/tests/test_doctor.py
```

```powershell
$env:PYTHON_KEYRING_BACKEND = 'keyring.backends.null.Keyring'
Remove-Item Env:MOXI_USAGE_STATE_HOME -ErrorAction SilentlyContinue
Remove-Item Env:CLAUDE_CONFIG_DIR -ErrorAction SilentlyContinue
& $timebound -s INT -k 30 300 uv run --locked python -m pytest -q -n 2 -p no:cacheprovider packages/directories/tests/test_doctor.py packages/directories/tests/test_backup.py packages/directories/tests/test_first_run.py packages/directories/tests/test_archives.py
& $timebound -s INT -k 30 300 uv run --locked python -m pytest -q -n 2 -p no:cacheprovider packages/machines/tests/test_doctor.py
```
