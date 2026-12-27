# moxi-directories

Moxi's directories module gives every project named folders beyond its code, one per
*directory kind*. A kind is a few settings: where its folders live, which sessions get
none, a size cap, a backup command, the line it adds to a session's start context, and
whether a cloud export takes it. Media is the first kind and ships with the module; you
add another with one setting.

A session in `~/code/alpha` gets this line in its start context, in every harness turns
serves (Claude Code, Codex, OpenCode), at every start, resume, clear and compaction:

```text
Media directory: ~/media/code/alpha (images, audio and video for this project: look here for them, and save new ones here)
```

with the folder written out in full. The folder need not exist yet: the first file an
agent saves there makes it. Each kind's root is backed up by a
command you set, such as rclone or restic, run after the turn that changed it, and
`moxi doctor directories` says `ok` only when nothing in the root is newer than the last
backup that worked. If you back the root up with your own tool instead, one setting says
so and doctor stops warning.

## Commands

- `moxi directories list [--path DIR] [--json]`: every kind, on or off, with its root,
  whether it has a backup command, is backed up elsewhere or has neither, and its folder
  for DIR (default: the current folder).
- `moxi directories show KIND [--path DIR] [--json]`: one kind's settings with where each
  comes from (the kinds file or the default), its folder for DIR and the rule that gave
  it, its last backup, and every project folder of the kind outside its root.
- `moxi directories find KIND ITEM [--path DIR] [--json]`: where ITEM is, in the kind's
  root and then each archive folder. ITEM is a relative path. Exit 0 when it is found, 1
  when every place answered and it is not there, 75 when an archive or the root was
  offline and it might still be there, 3 when the session has no folder, 2 for a bad
  item or an unknown kind.
- `moxi directories backup [KIND] [--new-root] [--json]`: back up now. With no KIND,
  every enabled kind with a backup command. It runs the command whether or not anything
  changed, makes no retries, waits for the run and prints each result. On a root it
  can't tell is the folder last backed up, it first says what it is about to do and
  waits for your word (see [The first backup, a new root and a new
  machine](#the-first-backup-a-new-root-and-a-new-machine)). It exits 0 when every run
  worked, 1 when one failed, 3 when a kind is held, its command names an archive or a
  root is left waiting for your word, 75 when a backup of a kind is already running (it
  names that process's pid), and 2 for a kind there is none of or one turned off, and for
  `--new-root` without a KIND. A kind backed up elsewhere runs nothing and says so.

`moxi-directories-backup` is the pass the timer and the session trigger run; you never
type it.

## Directory kinds

A kind's settings are rows of one table, `kinds`, kept in `kinds.toml` in directories'
config directory, one TOML table per kind:

```toml
[media]
backup = ["rclone", "sync", "{root}", "media-remote:media"]

[datasets]
root = "~/datasets"
start_line = "Datasets directory: {dir} (large data files for this project)"
```

`moxi config directories show` lists every row as `kinds.<kind>.<setting>`, `moxi config
set directories kinds.<kind>.<setting> VALUE` writes one and `unset` removes it. Each set
is checked by the setting's rule, and a refused set writes nothing.

| setting | default | what |
|---|---|---|
| `enabled` | `true` | whether the kind is in use: its lookup, start line and backup |
| `root` | `~/<kind>` | where the kind's folders live, one per project; `~` is your home folder on every OS |
| `exclude` | `[]` | folders whose sessions get no folder of this kind |
| `archives` | `[]` | folders read after the root, in order, for items you moved off it; read only |
| `versioning` | `none` | how the folders are versioned; `git` is refused for now |
| `cap_mib` | `0` | the most the root should hold, in MiB; 0 is no cap |
| `backup` | `[]` | the backup command, as a list of program and arguments; empty is no backup |
| `backed_up_elsewhere` | `false` | you back the root up outside Moxi, so Moxi runs no backup and doctor doesn't warn of none |
| `backup_retry_minutes` | `30` | after a failed run, how long an automatic pass waits before it tries again |
| `backup_timeout_minutes` | `240` | a backup still running after this is stopped and recorded as failed |
| `start_line` | `<Kind> directory: {dir}` | the start-context line; `{dir}` is the folder; empty is no line |
| `export` | `false` | whether a cloud export takes the kind; nothing exports a kind yet, and doctor warns when it is on |

A kind's name is a lower-case letter, then lower-case letters, digits, `-` and `_`, at
most 32 characters. `notes` is refused: notes keeps its own folder lookup for now.

A root is refused when it is your home folder or holds it (every session under home
would then get a folder of its own), and when it is, holds or lies inside another kind's
root or notes' root (with notes installed), since two roots that nest put the same files
under two backups and two caps. A file edited by hand can still hold such a clash, and
doctor's `kinds` row names it.

### Media

Media ships enabled, with its root at `~/media`, no cap, no backup command,
`backed_up_elsewhere` off, and the start line shown above. It is there whether or not the
kinds file names it; a row you set overrides that one setting. Media can't be removed,
only turned off:

```sh
moxi config set directories kinds.media.enabled false
```

### Adding a kind

One set makes a kind:

```sh
moxi config set directories kinds.datasets.root ~/datasets
```

The kind exists once the file holds its table, with every other setting at its default:
its start line reads `Datasets directory: <folder>`, it has no backup, and doctor says so.
Unsetting its last row removes it. The settings page in Moxi's browser shell shows and
edits the rows of kinds that exist, so make a new kind with `moxi config set`.

## Which folder a session gets

For a session in a folder, each kind's folder is the first of these that answers:

1. **project**: with projects installed, the folder the session's project row names for
   the directory kind (an absolute path as stored, or a relative path joined to the
   kind's current root). Adding a project with `moxi projects add` fills each enabled
   kind's computed path relative to its root, so moving the project's code keeps its
   folder and moving the kind's root takes the folder with it.
2. **excluded**: the session is under one of the kind's `exclude` folders: none.
3. **inside**: the session is under the kind's root: its own folder.
4. **computed**: the anchor is the session's project root (with projects), else the top
   of its git work tree (a linked worktree's main work tree), else the session's folder.
   An anchor under your home folder gives the root joined with the anchor's path below
   home: `~/code/alpha` gives `~/media/code/alpha`. Home itself gives none.
5. **none**: otherwise.

Paths compare without case on Windows, and through real paths, so a symlinked home or a
worktree gives the same folder. One project gets one folder, whichever subfolder or
worktree a session starts in, and every session anywhere inside one git repository shares
that repository's folder: every session under a notes repository at `~/notes` gets
`~/media/notes`. When projects is installed but can't be read, the rules go on without it
and the line says so in brackets.

### Archive folders

`archives` is a list of folders Moxi reads after the root. A cloud folder counts when it
is a normal folder on this machine, such as a OneDrive, Dropbox or iCloud Drive folder,
or an rclone or SMB mount. The first folder that holds an item wins. The root is always
where new items go. Moxi never moves an item from one folder to another. You do that
with your own tools.

```sh
moxi config set directories kinds.media.archives '["/mnt/media-archive"]'
```

On Windows an archive is a drive path or a UNC share. In PowerShell, TOML's single-quoted
strings keep each backslash as written:

```powershell
moxi config set directories kinds.media.archives '[''E:\media-archive'', ''\\nas\media'']'
```

An archive has to be an absolute path. It is refused when it is your home folder or
holds it, or when it nests with a root, an exclude folder, another archive or notes'
root. A folder below home, including a cloud folder, is accepted. A hand-edited clash
holds the kind: `list` prints it, and `show`, `backup` and `find` refuse it until the
clash is fixed.

The lookup still names one place, the folder names below the root. In an archive that
place is the same names. `moxi directories find KIND ITEM` looks in the root first and
tests the archives only when the root doesn't hold the item. It does not open the file.
A missing folder under an archive that answered is not there, and so is a project's
folder that was never made under a root that is there. These are "may be there" (exit
75): an archive that does not answer; a project's folder that held files and is now
missing; and, when the project's folder is missing, a root that lacks the marker of its
last backup or that used to hold files and is now missing. An empty root that is still
there is simply empty: moving every item into an archive leaves it that way on purpose.
A project whose row names a folder outside the root has no place in the archives, so
`find` looks only in that folder.

Backup and the size cap cover the root only. Doctor's `<kind>: archives` row says the
archives are not backed up, and the size row says they are not counted. A backup command
whose argument is a local absolute path that overlaps an archive is refused. A
destination that is not a path, such as a remote name inside a tool's own config, is not
checked. Do not point that at an archive: a sync that deletes at the destination would
delete the copy you moved.

These cases stay open. A different disk mounted at the same path looks like the archive.
An empty mount that was never recorded holding files, or a missing root that was never
recorded either, can answer "not there" rather than "may be there". A symlink whose
spelling is not the archive's configured path is not treated as the archive. After an
archive has answered, a mount that hangs on the later read can still hang that read.

## Backup

### Setting a command

`backup` is a list: the program, then its arguments. It runs with no shell, the same way
on Windows, macOS and Linux:

```sh
moxi config set directories kinds.media.backup '["rclone", "sync", "{root}", "media-remote:media"]'
moxi config set directories kinds.media.backup '["restic", "backup", "{root}"]'
```

`rclone sync` deletes at the destination: it makes the destination hold what the root
holds and nothing else, so a file gone from the root is deleted from the copy too, and a
sync of an empty folder empties the copy. Two commands keep the files the root no longer
holds. `rclone copy` deletes nothing at the destination. `rclone sync` with
`--backup-dir` moves each file it would delete or overwrite into that folder, which must
be on the same remote and outside the destination:

```sh
moxi config set directories kinds.media.backup '["rclone", "copy", "{root}", "media-remote:media"]'
moxi config set directories kinds.media.backup '["rclone", "sync", "{root}", "media-remote:media", "--backup-dir", "media-remote:media-old"]'
```

- `{root}` and `{name}` in an item are replaced by the kind's root and the kind's name,
  as plain text. Other braces stay as they are.
- `~` inside an item is not expanded, since there is no shell: write `{root}` for the
  root, and give other paths in full.
- The program is an absolute path or a name found on the PATH. A timer's PATH can differ
  from your shell's, so an absolute path is the safe choice; doctor warns when the
  program isn't found.
- An argument that is a local absolute path must not be an archive folder or lie inside
  or above one. `~` in an argument is not expanded, so write the path in full.
- One command covers the whole root: every project's folder of the kind is under it.
- It runs in directories' state directory, not in the root. Its output goes to
  `backup-<kind>.log` there, which holds the last run only.

A kind's backup command is the operator's to set. Their own `moxi config set` or `unset`
of `kinds.<kind>.backup`, at their terminal or on a Settings page they signed in from it,
goes through at once. A run from anywhere else, an agent's among them, asks their
approval of that exact change, whether it sets, changes or takes away the command, and
writes nothing; after their yes, the same command with `--request ID` makes it once. The
kinds file written by hand is not judged, and no other setting of a kind is held.

### When a backup runs

- **After each turn.** When an agent session's turn ends, or the session ends, a pass
  starts in the background for each enabled kind with a command or a cap. It waits a
  minute, so a run of quick turns starts one pass, then walks the root (names, sizes and
  times, not file contents, following no symlink or Windows junction) and runs the command when anything changed since the last
  backup that worked, when the command changed since, or when that backup is over 24
  hours old, and only on a root it knows is the folder that backup was taken of (see
  below). No turn waits for it.
  The module key `backup.session_end` turns this off.
- **On a timer.** With `backup.timer` on, a pass runs every 15 minutes outside sessions
  too, for files added there. It is off by default.
- **By hand.** `moxi directories backup`.

A failed run (a non-zero exit, the timeout, a program not found) is recorded for doctor
until a run works, and an automatic pass tries it twice more, `backup_retry_minutes`
apart. A pass doesn't
run the command when the root doesn't exist yet.

### The first backup, a new root and a new machine

A backup writes a small file, `.moxi-directories-root`, at the top of the root, and the
record of a backup that worked keeps its id and the root. An automatic pass (after a
turn, or on the timer) runs the command only on the root that record names, while it
still holds that file. On any other folder it runs nothing, since a sync run there would
leave the copy at the destination as bare as the folder:

- **The first backup.** With no record of a backup that worked on this machine, passes
  run nothing; you start the first one, `moxi directories backup KIND`.
- **A changed root.** After you change `root`, passes run nothing on the new folder.
  Change the root, move the files into the new folder, then run
  `moxi directories backup KIND`: the first backup of the new root then holds them all.
- **A new machine.** A machine with the same settings has no record of its own, so its
  passes run nothing until you back up by hand there. With a sync that deletes, that
  backup leaves only that machine's files at the destination: give each machine its own
  destination, or a command that keeps files.
- **A disk not mounted.** A root that was backed up but lacks that file now (an
  unmounted disk can leave an empty folder in its place) is refused, recorded for doctor
  with the fix to mount the disk.
- **A state file that can't be read.** A pass writes nothing over it and runs nothing.

For the first three the pass records why in the kind's state, and for all but a disk not
mounted doctor's `<kind>: backup` row asks for one backup by hand; that is no failed
backup, and nothing retries it. A backup by hand on any of these folders says first what
it is about to do: the folder, how many files and bytes it holds (or that it is empty),
the last backup's root and file count when they are known (or the state file it can't
read), and that a command that deletes at the destination, such as `rclone sync`, leaves
only these files there. At a terminal it then asks `[y/N]`, and only a yes goes on; the end
of the input is a no. Without a terminal, or with `--json` (which keeps standard output
JSON and puts the lines on standard error and in the result), it stops with exit 3 and
names `--new-root`, which goes on after the same lines with no question. For a root
missing its file, only `--new-root` goes on, at a terminal too. `--new-root` takes one
KIND, so one word backs up one folder; with no KIND, `moxi directories backup` backs up
each kind that needs no word and stops for the others with their lines. After the word
it writes a new file into a root that lacks the one recorded, writes a fresh state file
over one it can't read, and records the root. A root it knows needs no word, by hand or
automatic.

A backup leaves the file out of its walk. Two things the file can't tell. A root that
still holds it but only part of its files is backed up as it is, and a sync then
deletes the rest at the destination. And on a root Moxi can't write to there is no file:
a backup there that worked is recorded with none, and passes then run on that root by
its path alone, so an empty folder left at that path is not told from the root.

### Backed up elsewhere

If you back a root up with a tool Moxi doesn't run (a nightly backup of the whole disk, a
sync client watching the folder), say so:

```sh
moxi config set directories kinds.media.backed_up_elsewhere true
```

Moxi then runs no backup for the kind, clears any failure left from a command it had, and
doctor's backup row reads `ok`, naming the setting. Moxi doesn't check it: the setting is
your word. A kind has a command or this setting, never both, so the set is refused while
`backup` is not empty (unset it first), and a command is refused while the setting is on.

### Project folders outside the root

The command and the cap cover the root, and rules 2 to 4 above only answer folders under
it. Rule 1 can answer one outside it, from a project row's own folder set with
`moxi projects set KEY --dir <kind>=PATH` or stored absolute before the root moved; such
a folder is not backed up and not counted in the cap, and doctor's `<kind>: outside root`
row and `moxi directories show KIND` name each one with what it misses and the fix
(`moxi projects set KEY --no-dir <kind>`). After you change a kind's root, the same row
names the old root while it still holds files, so you can move them into the new one.
Removing a project with `moxi projects remove KEY` is refused when it would move where
an enabled directory kind's folder is found while that folder still holds files. With
archives, it is also refused while the project's place in an archive holds files, while
an archive does not answer, and while any enabled kind is held. Adding a project whose
root is at, below or above an archive is refused before that root is read; projects
names directories as the cause and exits 1.

## The size cap

`cap_mib` never stops a write. Past it, doctor's `<kind>: size` row warns with the size
and the three largest folders, and the kind's start line ends with `[over its size cap]`,
from the size the last pass measured, so every agent that starts sees it.

## The start list

turns asks each module on its `start.order` list for start context, and its default list
holds `directories` after `notes`. If you set your own list, add `directories` to it
yourself (`moxi config set turns start.order '[...]'` replaces the whole list). turns'
doctor tells you: its `start list: directories` row warns while directories is installed
and off your list.

turns' start count asks directories for the line a launch in a folder would get, before
the launch; it tests no archive folder and takes each as answering, so where an archive is
offline the start's line is a little longer than the count said.

## Doctor

`moxi doctor directories` shows these rows. It walks each root at most once and takes no
lock.

| row | ok | otherwise |
|---|---|---|
| `kinds` | the kinds file reads, and names each kind | `fail` when it can't be read, when it holds a root a set would refuse, or a kind with both a command and `backed_up_elsewhere` (its command is not run) |
| `<kind>` | | `off` for a kind turned off, and no other row for it |
| `<kind>: root` | the root, made or not yet | |
| `<kind>: backup` | backed up outside Moxi, by the setting; or a walk of the root matches the last backup that worked, with the same root and command; or nothing saved yet | `warn` for no command and no setting, a program not found, changes not backed up yet, a new root or command not run yet, no backup that has worked, a state file that can't be read, or a root missing the file its last backup left |
| `<kind>: outside root` | for a kind with a command, a cap or the setting: every folder is under the root | `warn` naming each folder outside it and what it misses, or that projects can't be read |
| `<kind>: archives` | when the kind has archives: each one answered; they are not backed up | `warn` when one did not answer, with the reason |
| `<kind>: size` | with a cap: the size, under the cap; archives are not counted | `warn` past the cap, with the three largest folders |
| `<kind>: names` | | `warn`, after a walk, with how many names under the root are not valid Unicode, which a backup program can skip or refuse |
| `<kind>: export` | | `warn` when `export` is on |
| `backup timer` | when a kind has a command: `backup.timer` is on | `off` when it is off, saying when passes run |

A failed run also shows as a `fail` record row, `backup.<kind>`, until a run works or the
kind is set backed up elsewhere.

## Settings

`moxi config directories` shows the two module keys, then the kinds' rows. Each is read
where it is used, so an edit takes effect at the next read.

| key | default | what |
|---|---|---|
| `backup.session_end` | `true` | start a backup pass when an agent session's turn or the session ends |
| `backup.timer` | `false` | also run a pass every 15 minutes, outside sessions |
| `archives.answer_wait_s` | `5.0` | seconds a command, doctor or show waits for archive folders |
| `archives.start_wait_ms` | `500` | milliseconds the start row waits for archive folders |

directories asks nothing at install or at a session start.

## API

Interface 1, `moxi_directories.api`, through `moxi.modules.load("directories",
interface=1)`: `kind_settings()` (every kind's settings as read), `kind_dir(name, path)`
and `kind_dirs(path)` (a `Resolution(dir, rule, warning, place)` per enabled kind for a
session in `path`, from one read of projects). `place` is the folder names below the
root. Interface 2 adds `find_item(name, path, item)`, a `Find(outcome, path, reason)`.
Load interface 2 when you call it.

## Install

Linux, Python 3.12 or later, and [uv](https://docs.astral.sh/uv/).

```sh
uv tool install moxi
moxi install directories
```

The first line installs `moxi`, Moxi's core, which provides the `moxi` command; the
second adds directories with turns. The repository's README, at
[CodeManEthan/moxi](https://github.com/CodeManEthan/moxi), covers the `moxi` command and
lists the other modules. A session reaches directories through turns, so a harness needs
turns' own setup: see
[turns' README](https://github.com/CodeManEthan/moxi/tree/main/packages/turns).

directories is written for macOS and Windows too (the backup command runs with no shell,
paths compare without case on Windows, and the timer is the core's), but it is verified
on Linux only so far.

## Dependencies

`moxi`, Moxi's core, and `moxi-turns`, which calls the start line and the backup
trigger. The `projects` extra (`moxi-projects`) anchors each kind's folder at a project's
root and lets doctor name project folders outside a root. The `notes` extra
(`moxi-notes`) lets a set refuse a root that nests with notes' root. directories reads
both only through their Python APIs.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-directories-v0.1.1/packages/directories/LICENSE).
