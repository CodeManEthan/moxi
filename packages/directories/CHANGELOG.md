# Changelog

## Unreleased

- Every warning and failure of `moxi doctor directories` opens with a plain sentence,
  and gives its remedy as words and, where one command runs as it stands and leaves
  nothing worse, that command apart from them. The backup row has a sentence for each
  state behind it; its command is a run by hand, `moxi directories backup KIND`, except
  where the command must be filled in, and for a root that is gone or lacks its marker,
  where `--new-root` stays in the words after what it does. A failed backup's record
  carries its sentence and words too. A kinds file or config that can't be read keeps
  its own fix; the pointer to `moxi config directories` that followed it is gone. The
  texts the backup command prints are as they were.
- The announcement gives the module's short line, `named folders for every project, such
  as media`, and the backup timer's title and purpose for the Services page; it announces
  schema 6 for them. The timer's unit file is unchanged.
- turns' start count (`moxi.turns.start_previews`) now gets directories' start line for a
  launch's folder, the one a start there gives, without testing an archive folder or
  writing anything; a folder that isn't there yet counts as the start once it is made.

## 0.1.1 (2026-12-24)

- A backup pass after a turn or on the timer now runs the command only on the root the
  last backup that worked was taken of, while it holds that backup's marker file. With no
  such backup on this machine (a first backup, a new machine), a changed root or a state
  file that can't be read, it runs nothing, writes nothing over that state file, and
  doctor's backup row asks for one `moxi directories backup KIND`. That backup says first
  what it will back up (the folder, its files and bytes, the last backup's root and file
  count) and that a command that deletes at the destination, such as `rclone sync`,
  leaves only these files there; it asks `[y/N]` at a terminal, and elsewhere stops with
  exit 3 unless given the new `--new-root`, which takes one KIND. A root missing its
  marker goes on by hand only with `--new-root`, and its fix now says to mount the disk
  first. A backup that works today goes on as before, with no question.
- Setting, changing or taking away a kind's `backup` command is now the operator's: an
  agent's `moxi config set` or `unset` of `kinds.<kind>.backup` asks their approval and
  writes nothing, and `--request ID` after a yes makes that change once. The kinds table's
  hook gains `preview` and `person_only`, and its `change` takes `base`, refusing a file
  that changed since the preview.
- A directory kind can name archive folders (`kinds.<kind>.archives`), read after its root
  in order. New items still go to the root. Moxi does not move items, and it does not back
  up or size-cap an archive. `moxi directories find KIND ITEM` reports where one item is.
  `archives.answer_wait_s` (5) and `archives.start_wait_ms` (500) set how long a command and
  the start row wait for archives to answer. Interface 2 adds `find_item`. A kind whose
  settings clash is held: list prints it, and show, backup and find refuse it.
- With projects installed, a project's row can name its own folder for a kind (`moxi
  projects set KEY --dir KIND=PATH`), and a session in that project gets that folder.
  `--no-dir KIND` clears it. A folder outside the kind's root is not backed up or counted
  in the size cap; doctor and `moxi directories show KIND` name it with that fix.
- Contributes to projects through the `moxi.projects` entry-point group (interface 4):
  `prepare` fills each enabled directory kind's computed relative path for a new
  project's root so moving the code keeps its folder and moving the kind's root takes
  the folder with it, and `refuse_remove` refuses removing a project when doing so would
  move where an enabled directory kind's folder is found while it holds files.

## 0.1.0 (2026-12-18)

- Named directory kinds for every project, such as media: found for each session, named in its start context and backed up by a command you set.
- The kinds table, `kinds.toml`, declared as a core config table: `moxi config directories`
  shows each kind's settings as `kinds.<kind>.<setting>` and `moxi config set` writes
  them, each checked by its rule. A set refuses the kind name `notes`, a root that is or
  holds the home folder or nests with another kind's root or notes' root, `versioning =
  "git"`, and a backup command beside `backed_up_elsewhere` (either order). Setting
  `backed_up_elsewhere` clears the kind's `backup.<kind>` doctor record.
- Media ships enabled, with its root at `~/media`, no cap, no backup command and
  `backed_up_elsewhere` off.
- The lookup: `kind_dir(name, path)` and `kind_dirs(path)` give a session's folder of each
  kind by the rules project, excluded, inside, computed and none, from one read of
  projects, with no git process; a symlinked home, a linked worktree and Windows
  spellings give one folder per project.
- A turns start row: one line per enabled kind with a start line and a folder, with
  `[over its size cap]` from the size a pass last measured. turns' default start list
  holds `directories` after `notes`.
- The backup pass, `moxi-directories-backup [KIND] [--settle]`: a wait lock and a run
  lock per kind, a settle minute for a pass a session event started, a walk of the root
  that follows no symlink or Windows junction as its fingerprint (with the change time
  on Linux and macOS) holding at most 24 hours, the command run with no shell and
  `{root}` and `{name}` replaced as plain text, the taken state with its root and
  command, retries after `backup_retry_minutes`, and a timeout. A root that is the root
  last backed up but lacks the marker file the pass wrote there (`.moxi-directories-root`)
  is refused, so a sync command never runs against the empty folder an unmounted disk
  leaves. The settings are read again before each run and before any record.
- The trigger on turns' `turn` and `gone` events, behind `backup.session_end` (on), and
  the core timer `backup` every 15 minutes, behind `backup.timer` (off).
- `moxi directories list`, `show` and `backup`, each with `--json`; `backup` exits 75
  when a run is already going.
- Backup times shown by `list` and doctor follow `time.zone` and `time.clock`.
- The API, interface 1: `kind_settings()`, `kind_dir(name, path)` and `kind_dirs(path)`.
- Doctor rows: `kinds`, and per kind `root`, `backup` (ok only when a walk matches the
  last backup with the same root and command, or naming `backed_up_elsewhere`),
  `outside root`, `size`, `names` (a warning for names that are not valid Unicode) and
  `export`, and `backup timer`. Each root is walked at most once, and doctor takes no
  lock.
- Backup times go through `moxi.times`, so directories needs moxi 0.1.12 or later; the
  release raises the floor.
