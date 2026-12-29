# Build report: sessions' doctor rows, short line and timer's words

Branch `claude/cloud-build-dw-b28`, from base `5194f7fe8d5a109912af94e7653d90a2f95b13c0`.
One slice, the whole stage. One package: `packages/sessions`.

## Slice 1: the whole stage

**Commit:** `01260c66` "sessions: give the doctor rows their sentences and words".

**What it built**

- `src/moxi_sessions/doctor.py`: every row that can be `warn` or `fail` passes `problem`
  and gives its remedy in parts (`fix_words`, and `fix_command` where one command runs as
  it stands). No row's name, state, order or `detail` changed, and when a row warns or
  fails did not change. No row passes a ready-made `fix` any more: every remedy in this
  file was the package's own text. The file has no `record()`, and `git grep` found no
  other core `Row` or `record()` in the package (`connector/__init__.py` makes the
  connector's own `StatusRow`, another type, left alone).
- The `cloud` row's helpers (`_read_terminal`, `_signed_in`, `_timer_unwritten`,
  `_pulls_said`) now hand back a small `_Fault` (line, sentence, words, command) in place
  of `(line, fix)` pairs. With one fault the row says that fault's sentence; with several
  it says so in one sentence and joins the remedies in the faults' order (`_remedy`): the
  first one's command is the row's command, a later one's command stands whole in its own
  step's words.
- `src/moxi_sessions/module.py`: `SHORT_SUMMARY = "reads each harness's session
  records"`; `ANNOUNCES` 1 to 6; the `cloud` timer gains `title` "Cloud sessions pull" and
  `purpose` "Copies the transcripts of your cloud Claude Code sessions onto this machine
  every five minutes." (a timer has no `needed_by`). `doc`, the command, the interval and
  the switch are as they were.
- `tests/rows-pending.txt` is gone (its one line was `doctor.py`).
- `CHANGELOG.md`: one entry. `README.md`: the one line that quoted the archives row's old
  fix text.
- Tests: ten test files, below.

**Files changed (15):** `CHANGELOG.md`, `README.md`, `src/moxi_sessions/doctor.py`,
`src/moxi_sessions/module.py`, `tests/rows-pending.txt` (removed), and the tests
`test_api.py`, `test_archives.py`, `test_cloud_doctor.py`, `test_cowork_roots.py`,
`test_cut_read.py`, `test_doctor.py`, `test_guard.py`, `test_retention.py`,
`test_upload_formats.py`, `test_upload_runs.py`. The note counted 13 or 14; the two more
are `test_api.py` (it pins `ANNOUNCES` and the whole `TIMERS` table, and now holds the
digest test) and `README.md`.

### Every changed row

"Config remedy" below is always the same pair: words `Show sessions' settings to see what
is wrong with their file, then correct it`, command `moxi config sessions` (the command
the rows named before; probed in a scratch home: it prints the file, the key and the
fault). "Access words" is `Check that your account may read the path the detail names`.
`<label>` is the harness's name (Claude Code, Codex, OpenCode, Muse Code, Grok Build,
Antigravity, Pi, Copilot CLI) and `<kept>` is `folder`, or `database` for OpenCode.

| row | when | old remedy | sentence (`problem`) | words (`fix_words`) | command |
|---|---|---|---|---|---|
| each harness | config unreadable | `moxi config sessions` | Sessions' settings cannot be read, so Moxi cannot tell where `<label>` keeps its sessions | config remedy | `moxi config sessions` |
| each harness | root can't be stat'ed | none | Moxi cannot read the `<kept>` `<label>` keeps its sessions in, so they are not shown | access words | none |
| each harness | a config key names a root that is absent | none | Sessions' settings name a `<kept>` for `<label>` that does not exist, so no `<label>` session is shown | Remove the setting `<key>`, so Moxi looks where `<label>` keeps its sessions by default, or set it to the `<kept>` that holds them | `moxi config unset sessions <key>` |
| each harness (folders) | root is not a directory | none | The place `<label>` should keep its sessions in is not a folder, so none is shown | Look at what is at that path: `<label>` keeps its sessions in a folder there | none |
| each harness (folders) | root can't be listed | none | Moxi cannot list the folder `<label>` keeps its sessions in, so they are not shown | access words | none |
| codex | imports file unreadable | none | Moxi cannot read Codex's list of imported threads, so it cannot tell which sessions were imported | Look at the file the detail names: Codex writes it, and Moxi only reads it | none |
| codex | a newer Codex writes unknown kinds or keys | `update Moxi to its newest release, which may know what this Codex version writes` | A newer Codex writes records this Moxi does not know, so the cache module leaves such sessions alone | Update Moxi to its newest release, which may know what this Codex version writes | none |
| codex | both of the two above | the same | Codex's list of imported threads cannot be read, and a newer Codex writes records Moxi does not know | the same | none |
| opencode | a table or column is missing | none | OpenCode's database is laid out in a way this Moxi does not know, so its sessions are not shown | Update Moxi to its newest release, which may know what this OpenCode version writes | none |
| opencode | any other unreadable database | none | Moxi cannot read OpenCode's database, so OpenCode sessions are not shown | access words | none |
| cowork | config unreadable | `moxi config sessions` | Sessions' settings cannot be read, so Moxi cannot tell where Claude Desktop keeps Cowork sessions | config remedy | `moxi config sessions` |
| cowork | on, no Desktop folder found | `moxi config set sessions cowork.desktop_dirs '["/path/to/Claude"]'` | Reading Cowork sessions is on, but Moxi found no Claude Desktop folder that holds any | If Claude Desktop keeps its files elsewhere, name that folder with moxi config set sessions cowork.desktop_dirs '["/path/to/Claude"]', putting the folder in place of /path/to/Claude | none (the line has a part to fill in) |
| cowork | a root can't be listed | none | Moxi cannot list a folder Claude Desktop keeps Cowork sessions in, so they are not shown | access words | none |
| cowork | unreadable parts in a root | none | Some of Claude Desktop's Cowork sessions cannot be read, so they are not shown | none | none |
| archives | config unreadable | `moxi config sessions` | Sessions' settings cannot be read, so Moxi cannot tell which archive folders to read | config remedy | `moxi config sessions` |
| archives | one folder (several folders) doesn't answer | `make it answer, or take it off claude.archives/codex.archives` | An archive folder does not answer, so the older sessions in it cannot be read (Some archive folders do not answer, so the older sessions in them cannot be read) | Make each folder answer, for example by connecting its drive, or take it off claude.archives or codex.archives in sessions' settings | none |
| older sessions index | config unreadable | none | Sessions' settings cannot be read, so the index of older sessions cannot be checked | config remedy | `moxi config sessions` |
| older sessions walk | config unreadable | none | Sessions' settings cannot be read, so Moxi cannot tell which archive folders to walk | config remedy | `moxi config sessions` |
| older sessions index | the store is missing its tables or out of date (`StoreError`) | none | The index of older sessions is not one this Moxi can use as it is, so older sessions are not listed | Wait for the next walk of the archive folders, which builds the index again | none |
| older sessions index | the file can't be read (`OSError`, `sqlite3.Error`) | none | Moxi cannot read its index of older sessions, so older sessions are not listed | Check that your account may read the file the detail names. The index holds nothing a walk of the archive folders cannot build again | none |
| older sessions walk | the index can't be read | none | How the walks of the archive folders went is not known, because their index cannot be read | Put the index right first, as the row for the index says | none |
| older sessions walk | a walk is offline | none | The walk of an archive folder failed or stopped, so its older sessions may be missing or out of date | Make the folder the detail names answer, for example by connecting its drive. The next walk then reads it again | none |
| older sessions walk | unreadable files, no walk offline | none | Some files or folders in an archive folder could not be read, so their older sessions are missing | Check that your account may read every file and folder under the archive folder the detail names | none |
| older sessions walk | both | none | The walk of an archive folder failed or stopped, and some archived files could not be read | the offline words, then `; and check that your account may read every file and folder under the archive folders` | none |
| retention | only Codex's compression is on | none | Codex compresses the sessions it writes now, and Moxi cannot read a compressed session | Turn features.local_thread_store_compression off in Codex's config.toml if Moxi should read new Codex sessions. Moxi changes no harness setting | none |
| retention | only a settings file or account folder can't be read | none | Moxi cannot read a harness's settings, so how long that harness keeps its transcripts is not known | Check that the file or folder the detail names is there and that your account may read it | none |
| retention | only a setting holds a value that isn't one | none | A harness setting that decides which transcripts are kept holds a value that is not one | Correct the setting the detail names in that harness's own settings file. Moxi changes no harness setting | none |
| retention | only sessions' config can't be read for the archive folders | none | Sessions' settings cannot be read, so the archive folders of a harness are not known | config remedy | `moxi config sessions` |
| retention | more than one of those kinds | none | More than one thing is wrong with how your harnesses keep their transcripts | Take the detail's parts one by one: each names a harness and its file, folder or setting. Moxi changes no harness setting | none |
| guard | switch unreadable | `moxi config sessions` | Sessions' settings cannot be read, so Moxi cannot tell whether the transcript-read guard is on | config remedy | `moxi config sessions` |
| guard | on, turns absent | `moxi install sessions --with turns` | The transcript-read guard is on, but turns is not installed, so nothing enforces it | Install turns, the module that enforces the guard | `moxi install sessions --with turns` |
| guard | turns' guard loader reports a problem | none | The transcript-read guard is on, but turns reports a fault in loading it, so it may not be enforced | See what turns' own checks say about its guards | `moxi doctor turns` |
| guard | turns has no shell interface | `moxi install turns` | The transcript-read guard does not judge shell commands, because the installed turns is too old | Install turns again to bring it up to date | `moxi install turns` |
| guard | roots can't be named (config) | `moxi config sessions` | Sessions' settings cannot be read, so the transcript-read guard lets every read through | config remedy | `moxi config sessions` |
| guard | the cut list can't be loaded | `moxi config sessions` | The transcript-read guard refuses every read that names a path while the cut list cannot be loaded | Show sessions' settings to see the cut_list setting, then make the file it names a readable cut list or name another | `moxi config sessions` |
| cloud (`fail`) | stopped, a copy used a model | `moxi sessions cloud enable` | Moxi stopped copying your cloud sessions, because a copy used a model | Turn copying on again once you have read what happened. This ends the stop that keeps a copy from using a model again | `moxi sessions cloud enable` |
| cloud (`fail`) | stopped, the copy couldn't be checked | the same | Moxi stopped copying your cloud sessions, because it could not check that a copy used no model | the same | `moxi sessions cloud enable` |
| cloud | config unreadable | `moxi config sessions` | Sessions' settings cannot be read, so Moxi cannot tell whether pulls of cloud sessions are on | config remedy | `moxi config sessions` |
| cloud | no terminal record | `type moxi modules in your own terminal` | Moxi has no record of your terminal, so a timed pull may not find Claude Code | Run a Moxi command in your own terminal, which records that terminal | `moxi modules` |
| cloud | the record can't be read, or is in a newer format | the same | Moxi cannot read its record of your terminal, so a timed pull may not find Claude Code | the same | `moxi modules` |
| cloud | no git on the record's PATH | `install git, or type moxi modules in the terminal that runs git` | A timed pull cannot find git where your terminal looks for programs, so each one fails | Install git, or run moxi modules in the terminal that runs git | none (the first alternative is no command) |
| cloud | no claude on the record's PATH | `install Claude Code, or type moxi modules in the terminal that runs claude` | A timed pull cannot find Claude Code where your terminal looks for programs, so each one fails | Install Claude Code, or run moxi modules in the terminal that runs claude | none |
| cloud | `claude auth status` didn't answer in time | none | Claude Code did not say in time whether it is signed in, so a timed pull may fail | Check again, since Claude Code may only have been slow | `moxi doctor sessions` |
| cloud | `claude` can't be run | none | The Claude Code that a timed pull would run cannot be started, so every timed pull fails | Check that the file the detail names is a program your account may run | none |
| cloud | its answer can't be read | none | Claude Code gave no answer Moxi can read about its sign-in, so a timed pull may fail | none | none |
| cloud | not signed in | `SIGN_IN_FIX`, lower case | Claude Code is not signed in, and a pull of a cloud session needs a claude.ai sign-in | Sign in to Claude Code with your claude.ai account: run claude in your own terminal and type /login | none |
| cloud | signed in another way | the same | Claude Code is signed in another way, and a pull of a cloud session needs a claude.ai sign-in | the same | none |
| cloud | the timer's state can't be read | none | Moxi cannot tell whether the timer that pulls your cloud sessions is in place | none | none |
| cloud | timer missing | `moxi install sessions` | The timer that pulls your cloud sessions is not in place, so nothing pulls them on a schedule | Install sessions again, which writes its timer | `moxi install sessions` |
| cloud | timer `nobackend` or `off` | none | the same sentence | none | none |
| cloud | the newest pull failed | `moxi sessions cloud list` | The newest pull of a cloud session failed, so its copy here may be behind | List the cloud sessions with each one's last answer | `moxi sessions cloud list` |
| cloud | the newest pulls of several sessions found none | `claude auth status with that config folder names the account; sign in to the one that has them, then moxi sessions cloud add SESSION for each set aside` | The newest pulls found none of their sessions, so Claude Code may be signed in to another account | Run claude auth status with that config folder to see the account, sign in to the one that has the sessions, then run moxi sessions cloud add SESSION for each one set aside | none |
| cloud | one (several) failing | `moxi sessions cloud list` | A cloud session keeps failing to pull, so its copy here is behind (Some cloud sessions keep failing to pull, so their copies here are behind) | List the cloud sessions with each one's last answer | `moxi sessions cloud list` |
| cloud | one (several) refused the empty repository | `moxi sessions cloud pull SESSION to try one again, or moxi sessions cloud remove SESSION` | Claude Code refuses to copy a cloud session (some cloud sessions) into the empty folder that Moxi pulls into | Run moxi sessions cloud pull SESSION to try one again, or moxi sessions cloud remove SESSION to take it off the list | none |
| cloud | one (several) set aside after refusals | the same | Claude Code kept refusing to copy a cloud session, so Moxi no longer tries it (… some cloud sessions, so Moxi no longer tries them) | the same | none |
| cloud | a pull's copy is still there | `claude purge <pull dir> -y, or remove the file` | A transcript that a pull copied is still in Claude Code's own folder, where it should not stay | Have Claude Code purge what it keeps for the folder pulls run in, or remove the file the detail names | `claude purge <pull dir> -y`, the whole path written |
| cloud | several of the above | each fix once, joined by `; ` | Several things are wrong with the pulls of your cloud sessions | each remedy's words once, in order, joined by `; then `; a later step's command follows its words after a colon | the first step's, when it has one |
| cut list | config unreadable (naming it) | `moxi config sessions` | Sessions' settings cannot be read, so Moxi cannot tell which cut list is set | config remedy | `moxi config sessions` |
| cut list | the file can't be read | none | The cut list set in sessions' settings cannot be read, so past sessions cannot be read | Make that file readable, or set cut_list in sessions' settings to another cut list | none |
| cut list | the file is no cut list | none | The file set as the cut list in sessions' settings is not one, so past sessions cannot be read | Set cut_list in sessions' settings to a file that moxi_sessions.api.make_cut_list wrote | none |
| cut list | config unreadable (checking entries) | `moxi config sessions` | Sessions' settings cannot be read, so the files on the cut list cannot be checked | config remedy | `moxi config sessions` |
| cut list | entries changed or gone | none | Files on the cut list changed or went away after the cut, so reads of them are refused | Make a new cut list if those sessions should be read as they are now | none |
| cut list | entries in an archive folder that doesn't answer | none | Files on the cut list are in an archive folder that does not answer, so they cannot be read | Make the archive folder the detail names answer, for example by connecting its drive | none |
| cut list | both | none | Files on the cut list changed or went away after the cut, and others cannot be reached now | the first words, then `; and make the archive folder the detail names answer` | none |
| shell tails | the kept file can't be read | none | Moxi cannot read the output it kept of ended shells, so an ended shell may show none | access words | none |
| uploads | the store can't be read | none | Moxi cannot read the store of sessions you uploaded, so they may not be shown | Check that your account may read the folders moxi paths sessions names for uploads | `moxi paths sessions` |
| uploads | only a format won't load | none | An upload format cannot be loaded, so files of that kind cannot be uploaded | Install again the package that brings the format the detail names | none |
| uploads | only stored files can't be opened | none | Some uploaded session files cannot be opened, so those sessions cannot be read | Check that your account may read the files the detail names, or upload them again | none |
| uploads | only the record disagrees with the store | none | The record of your uploads does not match the uploaded sessions that are stored | Upload a file when you next have one: every upload writes the record again from the store | none |
| uploads | only a stale run from the page | none | An upload begun on the Sessions page never finished and left its files behind | Upload from the Sessions page again, which removes what the unfinished upload left | none |
| uploads | several of those | none | Several things are wrong with the sessions you uploaded | each one's words, joined by `; then ` | none |

The exported constants keep their names: `GUARD_FIX` is unchanged (its words are the
command's list); `ARCHIVES_FIX` and `SIGN_IN_FIX` now hold the words as the row gives
them (a capital first, and `ARCHIVES_FIX` says more), since each is the row's
`fix_words`. Nothing outside sessions reads them (`git grep`).

### Rows no test reaches with their sentence

Lines are in `src/moxi_sessions/doctor.py` at the commit.

- 183: a root that can't be stat'ed.
- 349: cowork, config unreadable. 367: a Cowork root that can't be listed.
- 395: archives, config unreadable. 407: several archive folders not answering.
- 493: a walk offline together with unreadable files.
- 558, 560: retention, the config kind and the several-kinds sentence.
- 609: the guard with a loader fault. 630: the guard's roots unreadable.
- 787 (auth status timed out), 794 (claude can't be run), 832 (timer state unreadable),
  970 (cloud, config unreadable), 999 (no claude alone: the test that removes claude
  removes git too, so it reaches the several-faults sentence), and the plural forms at
  888, 898 and 908.
- 1072, 1099: cut list, config unreadable. 1118: changed and offline together.
- 1146: shell tails unreadable.
- 1172: the upload store unreadable. 1186: stored files that can't be opened.

### Tests and checks

All as user `checker`, `-n 2`, one run at a time, each bounded with `timeout -s INT -k 30`.

| run | result |
|---|---|
| `uv run --locked python -m pytest packages/sessions/tests -q -n 2` (the whole suite, plain) | 3237 passed, 13 skipped, 62 s |
| `uv run --locked python -m pytest packages/sessions/tests -m browser -q -n 2` (Chromium) | 457 passed, 24 skipped, 794 s |
| the ten changed test files and `test_contract.py` together, before the commit | 340 passed |
| `test_cut_read.py`, `test_upload_runs.py`, `test_cloud_doctor.py`, `test_upload_formats.py` (the changed tests that wait on time or run a process), five times | 88 passed each time |
| `uv run --locked moxi-dev check --only names packages/sessions` | exit 0 |
| `uv run --locked ruff check` on the two source files and ten test files | All checks passed |
| `uv run --locked moxi-dev check --static` | exit 0: tags, refs, names, ruff, release, pronouns, machine, times, reads, starts pass (179.5 s) |
| `uv run --locked moxi-dev check --only lint packages/sessions` | sync pass, lint pass, exit 0 |

No test is red, so none is red at the base either way. Nothing was run at the base on its
own. The browser suite was run although no page file changed, as the session's prompt
asks; its 24 skips were not looked into (the render tests are among what can't be made
here). No test was run twice but the five repeats above. The contract test
(`tests/test_contract.py`) passes with the waiting list gone, so check 10 reads
`doctor.py` whole.

One probe outside pytest, in a scratch home (`HOME`, `MOXI_HOME`, the XDG folders and
`MOXI_ANCHOR_HOME` under `/home/checker/scratch/home`): `moxi config sessions` on a
config file with an unknown key prints the file, the key and the fault; `moxi doctor
sessions` prints the new sentence before the detail and `fix: <words>. Run: <command>`;
`moxi paths sessions` names the two upload stores.

**What the next slice must know:** there is none; the stage is one slice.

## Decisions the design left open

1. **Rows that had no remedy got words where a true one exists** (the access words, the
   index and walk words, retention, cut list, uploads, the Codex imports file). Weight:
   minor. Each is advice in words, none a command but `moxi paths sessions` (uploads) and
   `moxi doctor turns` / `moxi doctor sessions` (guard loader fault, auth timeout), which
   only read. Forecloses nothing; a row the checker finds untrue can drop its words
   without touching another. Three rows stay without a remedy because none is known to
   be true: Cowork's unreadable parts, an unreadable `claude auth status` answer, an
   unreadable timer state, and a timer on a system with no supervisor.
2. **The config remedy keeps today's command, `moxi config sessions`,** where other
   landed stages name `moxi config <module> check`. Weight: minor. The rows named it
   before, and it prints the fault (probed). Forecloses nothing.
3. **A configured root that is missing gets `moxi config unset sessions <key>` as its
   command.** Weight: normal, since it is a new command on a row that had none. Run
   alone it leaves nothing worse: the key names a path that doesn't exist, and without it
   sessions reads the harness's default place. The words name the other way (set it to
   the right folder). Forecloses nothing.
4. **The record-your-terminal remedy is `moxi modules` as the command** (it was "type
   moxi modules in your own terminal"). Weight: minor. It must be run in the person's own
   terminal to help, which the words say; `Copy` then pastes there. The same remedy is
   kept for a record in a newer format, as before, though updating Moxi is the likelier
   cure: said here, not changed.
5. **Several faults in one `cloud` or `uploads` row give one counting sentence** ("Several
   things are wrong with …"), not the first fault's. Weight: normal. The detail still
   names each. It follows comms' row for unsent messages. Forecloses nothing.
6. **Retention's kinds are told apart from the answers' own fields** (`reason`, `value`,
   the harness, and the phrase `archive folders not known` that `retention.py` ends a
   brief with). Weight: minor; one constant in `doctor.py` repeats that phrase, and no
   test pins the pair, so a change of the phrase in `retention.py` would read as an
   invalid value. A follow-up could give `Retention` a field for it. Not built: it would
   widen the read API.
7. **`ARCHIVES_FIX` and `SIGN_IN_FIX` changed their text** (decision 1's form rule: words
   start with a capital). Weight: minor. They are names of `doctor.py`, not of the read
   API, and nothing else reads them.
8. **`test_api.py` and `README.md` make the stage 15 files**, at the cap. Nothing was cut.

Without the skills the brief names: the commit follows CONTRIBUTING.md and the log's
style (a `sessions:` subject, a plain body); module-shaping was not loaded, and the only
public surface touched is the announcement (`SHORT_SUMMARY`, `ANNOUNCES`, the timer's two
keys), which the design names.

**Switches:** none. No setting was added and nothing needs a step after landing.
**Deploy steps for the lead:** none.

## The cloud session

**The notes copy**
- Where: `/home/user/moxi-notes`, beside `/home/user/moxi` (and `/home/user/loadout`, left alone).
- Size 720M (`du -sh`), 34,433 files outside `.git` (the same count as `git ls-files`).
- How long its clone took can't be told from here: its `.git` was written at 06:46:16 UTC,
  five seconds before this session's first command.
- Read, all under `notes/designs/doctor-words/` but the last: `cloud-prompt-b28.md`,
  `brief-b28-build-1.md`, `base-b28-1.md`, `note-b28.md`, `slices-b28.txt`, `design.md`
  (whole), `lead-notes.md` (its headings, and the entries for B25, B10, the B9 and B12
  splits and the two of 2026-12-29), `facts.md` (the lines that name sessions), the first
  lines of `b25-build.md`, and section 7 of `notes/designs/ui-services-facts/design.md`.
- Not read though the brief names them: the earlier stages' build reports other than
  B25's opening, and `lead-notes-later-stages.md` beyond its headings. loadout's landed
  rows and comms' landed module and tests were read in the moxi checkout instead.
- Sent to and not there: none.

**What this session could not do that a builder on the lead's computer does**
- The rounds commands (claim, next, check, merge-target, finish, switch): not run; no switch was needed.
- The test machines: no mini-2, no mac-1, no `moxi remote run`; Windows and macOS are owed below.
- The commit step: no `moxi repo rules`, so no Commit-Check line; the message has no trailers and ends with the skip line.
- Skills: none loaded (commit, module-shaping); CONTRIBUTING.md was not read whole either, only its lines on `moxi-dev check`. The commit follows the log's style.
- Firefox and WebKit runs, a render set, and a look at a render test's picture.

**What had to be installed or worked around**
- uv's `native-tls`, the `checker` user, uv and the CA bundle copied, the checkout chowned, `safe.directory`: under a minute.
- `apt-get install tini`: about 20 s.
- `uv sync --locked` for the first run: about 40 s. Each later `uv run` rebuilt the 29 workspace packages (a few seconds each time).
- Chromium: Playwright asks for revision 1248 and the place holds 1243; symlinks `chromium-1248`, `chromium_headless_shell-1248` and `ffmpeg-1013` under `/home/checker/.cache/ms-playwright` point at what is there. A minute; the browser tests pass on it.
- Foreground commands here end after 120 s, not 10 minutes: the whole suite, the browser suite and the lint step ran detached with a log under `/home/checker`, and the static check was moved to the background by the harness; each was waited on, and nothing is still running.

**Times (UTC)**
- First command 06:46:21. The slice's push 07:24:55. The last push is the report's own, a minute or two after the token count below.
- Test and check runs took about 22 minutes of the wall time: the browser suite 13 min 50 s, the static check 3 min 40 s, the lint step 1 min 40 s, the whole suite 1 min 10 s (62 s of tests), the rest about 1 min 30 s.

**Tokens** (this session's transcript under `/root/.claude/projects`, each message id once, taken at 07:25:44 UTC, before this report was written)
- input_tokens 162
- cache_read_input_tokens 15,177,855
- cache_creation_input_tokens 240,793
- output_tokens 84,050
- requests 85

## Hand-in

state: done
left: none
owed: Windows, the ten changed test files, from the repo's root on mini-2: `uv run --locked python -m pytest packages/sessions/tests/test_api.py packages/sessions/tests/test_archives.py packages/sessions/tests/test_cloud_doctor.py packages/sessions/tests/test_cowork_roots.py packages/sessions/tests/test_cut_read.py packages/sessions/tests/test_doctor.py packages/sessions/tests/test_guard.py packages/sessions/tests/test_retention.py packages/sessions/tests/test_upload_formats.py packages/sessions/tests/test_upload_runs.py packages/sessions/tests/test_contract.py -q -n 2`
owed: macOS, the same command on mac-1
owed: Firefox and WebKit for sessions' browser tests, if the lead's computer runs them for a stage with no page change: `uv run --locked python -m pytest packages/sessions/tests -m browser -q -n 2 --browser firefox` and the same with `--browser webkit` (the flag is as pytest-playwright names it; not tried here)
owed: a render set: none is due from this stage, since no page file changed; said so the lead need not look
owed: the scoped check in the cloud (`moxi rounds check moxi/doctor-words B28 --wait`), which the lead or the queue sends; not run here

The stage is built in one commit, `01260c66`, on `claude/cloud-build-dw-b28`, pushed; this
report is the commit after it. Every failing or warning row of sessions has its sentence
and its remedy in parts, the package has its short line, the cloud timer has its words,
and the waiting list is gone. On Windows a row's held command is quoted for PowerShell;
the tests compare plain words that need no quoting, and the one path in a command
(`claude purge`) is compared through `moxi.terminal.pasted_line`, so they should hold
there, but that is unproved until the owed run. The brief says the builder finishes; this
build hands in and runs no finish. The rows no test reaches are listed above for the
checker, and decisions 3 and 5 are the two worth a lead's look.
