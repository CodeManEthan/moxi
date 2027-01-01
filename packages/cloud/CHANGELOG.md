# Changelog

## Unreleased

- `moxi cloud past-sessions` limits by number, not days: the `repos` row's
  `sessions_most`, a whole number above 0 (1000 by default), lists the project's newest
  sessions up to it, newest first, in place of `sessions_days`. A row that still holds
  `sessions_days` is set and read without failing, its days count for nothing, and
  `moxi cloud script` and `moxi cloud past-sessions` each say once on stderr that
  `sessions_most` took its place; the script carries the row without it.
  The list, the pull, `moxi cloud setup`'s line, the help and the README say sessions;
  `--json` gives `most` in place of `days`.
- `moxi cloud past-sessions`, in a cloud session, lists the project's past sessions from
  the repo its `repos` row names in `sessions_repo`, the newest of those started in one of
  its `sessions_folders`, up to `sessions_most` (1000 by default), and pulls the ones
  named, or with `--all` every one, whole, in parts of about 200 MB, so `moxi sessions
  read` opens them. It works in a clone of its own that holds exactly the pulled paths
  after any cut call, and when git is refused it says to attach the repo without cloning
  it and exits 3. `moxi cloud setup` names the command in one line, the script installs
  sessions with its `secrets` extra, and the repo counts as a data repo for the trigger
  gate; it is not in the link `moxi cloud start` prints. The README gives the repo's
  layout. On Windows its git runs with `core.longpaths`, and a pulled file that can't be
  opened there is named with its reason. The pulled files hold the commit's bytes,
  whatever git's line-end settings say.
- Each warning and failure of `moxi doctor cloud` now says what is wrong in one
  sentence. Its remedy is given as words and, where one command is safe to run alone,
  that command, quoted for this system's shell, so a folder with a space or a backslash
  stays one word. A fix loadout's push state or a settings error gives stays whole beside
  the sentence. The module gains its short line.
- The notes watcher registers a pre-push gate through each watched clone's local Git
  config or hooks directory. The `notes watcher` row warns when Git skips the gate, the
  gate is disabled, or registration fails. Manual pushes through the gate are checked for
  credentials in outgoing commit files, messages and new file names. The watcher holds
  notes with a credential in a new name and keeps saving other notes. Both scans can reuse
  a credential in note text when any note on the last fetched default branch already has
  the same finding and origin has a single matching fetch and push address. The gate
  applies that allowance only to pushes to that address, and only while the address has
  every commit of that last fetched branch. This supersedes the earlier entry on clone
  config. The watcher still saves from its own work tree.
- In a cloud session, the notes watcher saves what the session writes whatever branch a
  notes clone is on, and what an agent commits by hand as well. It saves from a work tree
  of its own (`notes-trees/` in cloud's state folder) and changes nothing in the clone: no
  file, index, branch or config. Each clone, and each work tree an agent adds to one, has
  its own `notes-cloud/<id>` branch. New text is saved whoever brought it, also with a
  merge, a pull or a cherry-pick. An older text or a missing file changes what is saved
  only when git did nothing but commit since the last look, so switching branches, pulling
  or stashing deletes nothing and brings back no older text. When a reset, a stash or an
  aborted merge undoes a deletion or an older text, the saved note has its earlier text
  again. An edit of an older text is saved beside the newer one, as `<name>.copy-2.<ext>`.
  The doctor's `notes watcher` row warns whenever a note has waited two minutes, and at
  once of anything that keeps one back, such as a refused push or a held file. It names,
  without a warning, a new note git ignores, which isn't saved, and a note whose older
  text or missing file didn't count. The environment script's last step removes the
  watcher's work trees; print and paste the script again to get it. This replaces what the
  two entries on the notes watcher below say about the id in a clone's git config, a clone
  on another branch and a commit made by hand.
- cloud runs git through the core's `moxi.git.run`, so it needs the core version that has
  it. The folder decides the repository, not a `GIT_DIR` in the environment; settings given
  in `GIT_CONFIG_COUNT` or `GIT_CONFIG_PARAMETERS` still reach git.
- The notes watcher holds a changed file as `credentials/unscanned` whenever git doesn't
  give its text.
- A git that gives no answer, or that refuses a folder, no longer reads as "no". `moxi
  cloud start`, the script, setup and the doctor say what git said, or that it took too
  long, where they said that a folder is in no work tree or has no remote. `start` refuses
  when git can't say whether the folder is in your notes repo and the notes root lies in
  the folder's work tree. The watcher keeps a failed push on its record, and says that it
  can't tell what waits.
- Helper processes start with `-P`, so they run the same from every folder.
- cloud reads a git remote with the core's `moxi.github`, which takes the place of its
  own `moxi_cloud.github`, so it needs the core version that has it. An origin on
  `ssh.github.com`, GitHub's SSH host on port 443
  (`ssh://git@ssh.github.com:443/<owner>/<name>` or `git@ssh.github.com:<owner>/<name>`),
  now names its repo wherever cloud reads one, and so does an SSH host alias whose
  hostname is `ssh.github.com`, where cloud resolves aliases (`moxi cloud start` and the
  doctor). Every other remote reads as before.
- In a cloud session, the notes watcher keeps saving: every change to your notes goes to
  the session's one `notes-cloud/<id>` branch, where each save could end on a branch of
  its own or not be made at all. A push that failed is tried again about every minute
  until it works, with no new change needed, and `moxi cloud doctor` shows since when it
  has been refused, also when the clone was away for a while, and why a commit failed.
  When the watcher is stopped, it commits every clone first and then tries each waiting
  push once more, within 30 seconds in all. The branch's id is kept in each clone's git
  config too (`moxi-cloud.notes-branch-id`), so a lost state file no longer ends the
  saving.
- The notes watcher keeps knowing a clone's default branch once other branches are on
  the remote: it asks `origin` and records the answer in the clone (`origin/HEAD`).
  Where it can't be known, the clone is left alone and the doctor says why. A commit
  made by hand is seen on a detached HEAD too, and so are one with an empty email and a
  watcher's commit amended by hand; a clone you switch back to its default branch is
  left alone, and the count of paths not pushed leaves out what the export already has.
- `session_guards.enabled`, off by default: `moxi cloud script` carries your guards
  into cloud sessions, with turns (interface 11), the guards' modules, the settings they
  name, your guard files, turns' `guards.run` and last `moxi turns cloud-hook enable`,
  which seals only what matches; it says on stderr and in the script's first comments what
  it carries and who can read it, and is refused, with no script, when the guards can't go
  whole, turns can't carry them, or the text passes 64,000 bytes. `moxi cloud setup` says
  whether the guards decide in the session, and the doctor has a `session guards` row. The
  trigger gate's guard names its settings (`SETTING_KEYS`).
- The notes watcher's installs of repo, secrets and turns get `install_from`'s `--from`
  lines, and a module the session installs already isn't installed again.
- `start --cli` on the private terminal hands the session link `claude` printed to
  sessions' list of cloud sessions (`cloud_add(link, source="cloud-cli")`, sessions'
  interface 18), also when `claude` ended badly or ran past `cli_wait_s`. sessions is a
  new optional link, the `sessions` extra; without it nothing is handed over, and a
  refusal or failure is one `warning` line.
- The refusal of a `tasks` row names the task and the reason, as a fire's does.
- On Windows, `moxi cloud start`'s memory export line and the doctor's memory export row
  say that cloud leaves that step out there.
- A fire says what kind of answer it got (interface 3): `Started` gains `ready` (false
  when a person must first fix cloud's settings, the task, its URL, its token or the
  machine's proxy setting), `sent` (false when no connection was made or nothing was
  sent), `status` (the HTTP status) and `retry_after_s` (the `Retry-After` header in whole
  seconds). Each is None on a start that isn't a fire. Interfaces 1 and 2 load as before.
- A fire's refusal never shows a Fire URL or a proxy's, since either may hold a password.
- A task's URL with a broken `[...]` host is refused as a setting that doesn't read, where
  it raised an error.

## 0.1.0 (2026-12-18)

- `moxi_cloud.api.fire(name, text)` starts a run of a scheduled task you made on
  claude.ai through its API trigger, from any process: the new `tasks` setting names
  each task's Fire URL, and its token is the file `<name>.token` in cloud's state folder,
  never printed. It returns a `Started` with `how="fire"` and never raises.
- `moxi cloud watch` no longer fails on a system without `os.getuid` or `SIGHUP`:
  every clone there counts as the watcher's own, and the watcher stops on `SIGTERM`
  and `SIGINT`.
- A project's notes reach its cloud sessions (interface 2): `moxi cloud start
  --notes NAME [--no-own-notes]`, `api.start(notes=, own_notes=)` and
  `api.notes_choices()`. `moxi cloud notes` pulls an export in mid-session,
  `moxi cloud setup [--no-own-notes]` brings the project's own export in, and
  `moxi cloud watch` sends notes written in a session home on
  `notes-cloud/<id>` while it runs.
- The first version.

- `moxi cloud script [--env]` prints the setup script and the environment variable lines
  for a Claude Code cloud environment, the same for every project.
- `moxi cloud setup`, inside a cloud session, places loadout, names the data repos still
  to attach, and hands the project's memory export to memory. It is safe to run again.
- `moxi cloud start [KEY] [--task TEXT] [--open | --cli]` checks the loadout folder is
  current on GitHub, has memory export the project, and prints the session link. With
  `--cli` it runs `claude --cloud` instead: on your own terminal when you are at one and
  no agent session started the run, else on a private terminal that stops at Claude
  Code's folder trust question and at `cli_wait_s`.
- Interface 1, `moxi_cloud.api`, gives the start as data: `start(...) -> Started`.
- `moxi doctor cloud` checks the settings and repos rows, the loadout folder and its
  push, notes, memory's export folders, what `start --cli` needs here, and
  `install_from`.
- The trigger gate, a turns guard `cloud.triggers` behind two switches, both off by
  default: `triggers_guard.round` lets a cloud task that changes a repository start only
  from a commissioned stage of a round, and `triggers_guard.setup` holds a trigger to
  cloud's environment and the loadout repo. It judges Claude Code's `RemoteTrigger`
  calls, `claude --cloud` in shell and PowerShell commands, and `moxi cloud start --task`
  run by an agent, records admissions and refusals under cloud's state folder, and fails closed.
  `moxi doctor cloud` reports a switch on without what it needs. turns, rounds and comms
  are optional extras.
- The trigger ledger: with turns, an after-tool row naming `RemoteTrigger` writes each
  trigger a `list`, `get`, `create` or `update` result shows to `triggers/ledger.jsonl`
  (no brief text, the brief's hash and declaration lines), and a line for each list page.
  Because `list` returns only the newest page, a page feeds the ledger when it is newest
  first and reaches back to a trigger an earlier page held, or when it is the whole list.
  `moxi cloud triggers check [--all]` joins it with the admissions by brief hash and
  tells, once each, the builds no admission covers (one counting line for those made
  before the round half was first on), each declared non-build, the refusals per session
  since the last check, each list page that did not feed the ledger, and a ledger no page
  fed within `triggers_check.fresh_s`, to `triggers_check.tell`, and each admitted build
  to its round's lead, through comms' teller under the new reserved name `cloud`; without
  comms it prints. `moxi doctor cloud` shows the row's registration, warns while its
  newest ledger line is unread, names the one-page limit until a page feeds the ledger,
  and shows the results turns dropped.
- The trigger gate judges Pi's `bash` and `powershell` calls by their `command`, a
  `codemode` script's nested calls included: `powershell` read as PowerShell, `bash` as a
  POSIX shell. Pi's row is declared to turns only while turns' guard table lists Pi, so the
  guard loads as before where it doesn't.
