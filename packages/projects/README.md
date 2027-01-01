# moxi-projects

Moxi's list of named places: projects, their roots, kinds and agents.

A project is a key, such as `alpha`, standing for a directory, its root. Other Moxi
modules take the key wherever they take a path, and file what they keep under it: repo's
git hooks, services' rows, notes' folders, the launcher's launches. Each project has a
kind, may name a lead agent and any number of associated agents, and, with the notes
module, may keep its notes in a folder of its own.

```sh
moxi projects add alpha --root ~/code/alpha
moxi projects list
moxi projects find ~/code/alpha/src     # alpha
```

## Commands

| Command | Does |
|---|---|
| `moxi projects add KEY [--root DIR] [--create] [--kind KIND] [--lead NAME] [--notes-root DIR] [--dir NAME=PATH]...` | add a project; `--create` makes the root first (for most kinds a directory, `git init` and an empty first commit) |
| `moxi projects set KEY [--root DIR] [--kind KIND] [--lead NAME \| --no-lead] [--notes-root DIR \| --no-notes-root] [--dir NAME=PATH]... [--no-dir NAME]...` | change a project's fields |
| `moxi projects remove KEY` | remove a project; its files stay |
| `moxi projects list [--kind KIND]` | every project, by key |
| `moxi projects show KEY` | one project with its lead, associated agents, GitHub repo and when it was added |
| `moxi projects find [PATH]` | the key of the project PATH (default: here) is in, or nothing |
| `moxi projects kinds` | the kinds, built in and contributed, and any contribution that won't load |
| `moxi projects agents add KEY NAME`, `agents remove KEY NAME` | add or remove an associated agent |
| `moxi projects promote SLUG KEY [...]` | make one of notes' inbox one-offs a project (below) |

Every verb takes `--json`. A write prints the project as it now stands, and `remove`
prints it as it was. `--root` and `--notes-root` paths are made absolute: `~` expanded,
a relative one against the working directory. `--dir NAME=PATH` takes an absolute path
(`~` expanded), stored as given, and `--no-dir NAME` clears that entry; a name is a
lower-case letter followed by lower-case letters, digits, `-` and `_` (at most 32
characters), and `notes` is reserved while `notes_root` is its own field. `--notes-root`
needs the notes module installed.

Exit codes: 0 done; 1 an error, such as a store that can't be read or a module's part of
projects that won't load; 2 asked wrongly; 3 refused, such as a taken key or no such
project; 75 the store stayed locked, try again. A refusal prints its reason and the
command that fixes it.

## Keys, roots and agents

A key holds only letters, digits, `.`, `_` and `-`, starts with a letter or a digit and
doesn't end with `.`. Keys are unique ignoring case and looked up ignoring case, and no
key is a Windows device name (`con`, `nul`, `com1`), since other modules use a key as a
folder name. A root is an absolute directory, unique among projects, and may not exist
yet: a project can be added before it is cloned. `find` matches the deepest root a path
is under, and a linked git worktree counts as its main work tree.

A project's GitHub repo, `github`, is no field you set: `moxi projects show` and the
opened project on the page ask git for it each time, so it never goes stale. It is the
`owner/name` that the `origin` remote of the root's own git repository names, in any of
the forms the core's `moxi.github` reads (HTTPS, SSH, an SSH host alias whose `ssh -G`
hostname is GitHub's, a cloud session's git proxy). A root that is no repository, has no
`origin`, or whose `origin` is not on GitHub has none, and so does a root below the top
of another repository's work tree (a home folder kept in git, say): that repository isn't
the project's own. When git doesn't answer within a few seconds there is none either. Only
the `owner/name` is shown, never the address, which can carry a user name or a token.
`show` prints `github none` for none, and `show --json` carries `github`, a string or
`null`; `list`, `find`, the read API and the chat apps' tools don't carry it.

An agent name is any word without spaces. The lead is never also an associated agent.
Whether a name is a live agent anywhere is not projects' question.

## A root `--create` makes

`moxi projects add KEY --root DIR --create` makes DIR, with any missing parents, and for a
kind that makes a repository runs `git init` in it and makes one empty commit with the
message `First commit`, so the project has a branch a build can start from at once.
`moxi projects promote --create` makes its root the same way.

- The commit is made under your own Git name and email. Git is told not to guess them
  (`user.useConfigOnly`), since a guessed address holds the computer's name.
- It is not signed, whatever `commit.gpgSign` says, since signing can bring up a password
  window. Your own hooks run, as at any commit.
- `git init` and the commit share one time limit: 30 seconds from a terminal, 20 from the
  page.
- When Git has no name and email, the add still succeeds, and the repository stays without
  a commit. One warning says so, with the two `git config --global` commands that set
  them and the `git -C DIR commit --allow-empty -m "First commit"` that makes the commit
  afterwards. When the commit fails another way (a hook of yours that refuses, the time
  limit), the warning carries Git's own words in place of the reason.
- A repository that was there before the add (`moxi projects add` without `--create`) is
  left as it is, with or without a commit.

## The projects folder

The setting `projects_dir` (`Projects folder` in Settings, under Projects) names the
folder a new project's folder goes in, under its name. It is empty as shipped, and Moxi
suggests no folder of its own.

```sh
moxi config set projects projects_dir ~/projects
```

It takes a whole path or one starting with `~`, the home folder on every system (on
Windows `~\` too, a drive's root such as `D:\`, or a `\\server\share` folder); a relative
path is refused. The folder need not exist: it is made with the first project made in it.
The page server gives the setting back at `/api/new-folder`, with the home folder and the
separator the system's paths use, and saves a folder sent to `/api/projects-dir` as the
command above does.

Home's Add project form starts there. It opens on `A new folder` for a kind whose folder
Moxi may make: `Where it goes` holds the projects folder in `~` form, and what is typed
there counts for that project alone; `Make this my default` beside it saves what it holds
as the setting, and shows while it holds a whole path that isn't the saved one. With no
setting the box is empty and the add waits for a folder. `Name` is the folder's name and
the project's at once: `robotics` makes `~/projects/robotics`, with a Git repo in it. A
parent that isn't there is made too. A new folder that is there already with files in it
holds the add, with `Use that folder`, which goes over to `One I already have` with that
path; an empty one is taken, and its Git repo made in it. Under `One I already have` the
project takes its folder's name; `A different name in Moxi`, under More settings, gives
another, and opens by itself when the folder's name can't be one. `Lead agent` stands right
under the name: until you type in it, it holds the project's name and `-lead`
(`robotics-lead`), and follows the name as it changes; a lead you type stays, and a box
you clear stays empty, for a project with no lead. The prefilled lead's questions are read
as a typed lead's are, so nothing that names a lead is sent before its questions were on
the screen.

A folder typed under `One I already have` that isn't there stops the add: the form says
`That folder doesn't exist. Make it?`, and `Make it` makes it as a new folder is made,
with its Git repo (or none, for a kind that is a plain folder). It goes through the same
press as `Add project`, so the questions for a folder about to be made show before
anything is sent; a changed path takes the mark off. For a kind whose folder Moxi may not
make, it asks you to make the folder first. A folder that didn't answer in time isn't
known to be missing, so the add goes ahead. `moxi projects add` still takes a folder that
isn't there and says so.

`Also make a GitHub repo for it`, under the lead, is off unless you tick it, and shows only
while the page server's `gh` is signed in to github.com and there is a Git repo to
connect: a new folder of a kind that gets one, or a folder you have with one in it.
Ticked, `Private` is picked and `Public` is one click; the line under them names the repo,
`your-account/NAME`, the project's name in Moxi. With `Public`, while an installed package
offers its check for a public repo (publishing's public mark, the one
`moxi publishing enable` sets), `Check everything for keys and private names before it
goes public` shows, ticked; untick it for a public repo with no check. A name your account
has already holds the add. The repo is made after the add, as a second request to the
page server (`POST /api/github-create`), with `gh repo create ACCOUNT/NAME --private` or
`--public`, `--source` the folder and `--remote origin`: it connects the folder and pushes
nothing. Every `gh` it runs is pointed at github.com whatever `GH_HOST` says, asks
nothing, and, while the desktop's keyring is locked, can't reach it, so a token kept there
reads as none and no password window comes up. `gh` is looked up on the page server's
PATH, then on the PATH of your terminal's record. GitHub refusing leaves the project as it
is; the form says what `gh` said and the command that tries again, and likewise for a
repo made but not connected, no answer in time, a check that couldn't be switched on, and
a folder connected already.

Home's window stays open until everything the press started has ended: the hand-over to
the launch box (`moxi-projects-added`) closes nothing, and the form's
`moxi-projects-add-ended` closes it when there is nothing to read. Escape, a click outside
or `Close` close it at once; the form stays in the page meanwhile, so the GitHub repo is
still made, and what came of it shows under Home's Projects heading.

## Kinds

A kind says what a project is. projects has two built in, `project` (a code project: a
directory, usually a git repository; the default) and `agent` (an agent's home
directory), and other modules add their own: notes adds `topic`, a subject with no code
(see Promote). A module that adds a kind may give its defaults, such as a root, check a
row of its kind before it is written, and refuse a remove while it still holds the
project: services while a service names it, notes while removing it would move where the
project's sessions find notes that are already there.

## Questions at add and set

Other modules may ask about a project after its row is written. Publishing asks at add
whether to keep a git repository's history publishable. With a terminal on both stdin
and stdout and without `--json`, `moxi projects add` and `moxi projects set` prompt for
each question. Press Enter to take the suggested answer. Without a terminal or with
`--json`, each unanswered question gets a `not asked:` line naming the command that
sets it later. The JSON carries those lines in `asked`. Projects acts on a question
with a preset in either case (`answered` in JSON). A failed answer leaves the project
row as written and gives a warning with the command to run.

The Add panel shows questions below its other fields. Edit also asks when you change
the lead. If you press Enter or the submit button before the
questions appear, the form shows them and focuses the first one. Review the answers
and submit again to send them. When the preview can't be read, the result lists any
questions left unasked. Edit stays open if the save has a warning, note or unasked
question.

A module asks through projects' contribution interface 3. `questions(fields)` gives
the questions for the row, and `answer(project, key, value)` acts on each answer outside
the store lock. To ask at a set as well, declare `ASKS_ON_SET = True` in the link module.
At a set, `fields["changed"]` lists the names of the changed fields, such as `lead`.
At an add, `fields` has no `changed` key. In a page preview, `lead` may be a name typed
so far. From the same interface on, a link module may offer `on_removed(project)`,
called after a remove has taken the row away, to let go of what the module keeps under
the project's key. See the contract in `moxi_projects/contributions.py`.

A module whose part of projects won't load blocks only what it bears on: a remove, since
it can't say whether it holds the project, and an add or set of a kind no loaded module
declares. Any other add goes ahead with a warning naming it. `moxi projects kinds` and
`moxi doctor projects` name it with the fix: repair it, or `moxi uninstall` it.

## The packages a project's agents are told about

A project can keep a list of the Moxi packages its agents aren't told about at their
start. projects keeps the names that are left out, never those that are told, so a
package installed later is told about by itself. The list is the setting
`packages.left_out_by_project` in projects' config: a table from a project's key to package names.

```toml
[packages.left_out_by_project]
robotics = ["machines"]
```

Keys are matched ignoring case, as projects matches them everywhere. projects keeps the
list and reads it back: other modules ask for it through the API's
`packages_left_out(key)` (interface 5), which answers the names for one project and an
empty list for a project that has none. Moxi's launcher reads it at each launch, resume
and relaunch in the project, so those agents start without the texts of the packages it
names; it counts from an agent's next start. An agent started without the launcher, such
as by the harness's own command typed in the project's folder, is still told about all of
them.

You pick it with tick boxes: under More settings on Home's Add project form, every one
ticked at first, and in Edit on the Projects page at any time. A box stands for each
package that has a text at an agent's start, with the words ui's page shows for it. The
add form leaves out a package that asks its own question there, and writes `rounds` into
the new project's list when rounds' question is answered no. An add writes no list from a
terminal, or from a page that may not change it.

**Only you change it.**

- `moxi config set projects packages.left_out_by_project '{robotics = ["machines"]}'` typed in your
  own terminal changes it at once. The value is the whole table.
- The same command run by an agent changes nothing. It becomes a request that you
  answer, and the agent runs it again with the request's id after your yes. `unset` is
  held the same way.
- The Projects page's server has a route for it, `POST /api/packages-set`, which takes
  one project's whole list. It is taken only from a page opened from your own terminal
  (`moxi ui open`): the browser shell marks such a page's requests, and the route refuses
  one without the mark. A `moxi-ui` too old to give the mark counts as no mark.
  `GET /api/packages?key=KEY` lists the packages that have a text at an agent's start,
  each with the two lines of its announcement and whether the project's agents are told
  about it, says whether this page may change the list, and gives as `left_out` every
  name the project's list holds, those it doesn't show among them. Edit reads it again at
  Save and writes that list with only the ticks changed on its page changed in it, so the
  names it doesn't show, and one another page changed meanwhile, stay. It asks turns which packages
  those are, so without turns the list is empty. The launcher's own text is never in it.
- No `moxi projects` command changes the list.

This guides agents that follow their rules. It is not a lock: the config file is yours
and any program running as you can edit it.

**The list goes with the project.** `moxi projects remove` and the page's Remove take
the project's entry out of the table, whoever runs them, so a new project of the same
name starts with every package told about. Other modules that keep something under a
project's key hear of the remove too: a link module may offer `on_removed(project)`,
which projects calls once the row is gone. If the entry can't be cleared, or a module
can't let go, the project is removed all the same and the answer says what stays and the
command that clears it: a `warning:` line from the command, and `warnings` in the page
route's answer.

## The store

The list is one SQLite file, `projects.db`, in projects' data directory (`moxi paths
projects` names it), readable by you alone. The first write makes it; a read never
writes. Other modules read it in process through projects' API, interface 1
(`list_projects`, `get`, `for_path`, `kinds`), reached with
`moxi.modules.load("projects", interface=1)`. Interface 2 is interface 1 and
`for_paths`, which answers many paths' projects with one read of the store, each by
`for_path`'s rules; interface 3 adds `Project.dirs`, a read-only mapping of directory
name to stored path (an absolute path, or a relative path with no `..` part resolved by
the module that owns the name); a module that calls either loads projects with that
interface, so an older projects reads as absent. Interface 4 is interface 3 and
`agents_dir`, `make_agent_project` and `take_back`, which make an agent's own folder and
its project together and take them back (below); they are the API's only writes.
Interface 5 is interface 4 and `packages_left_out`, the packages a project's agents
aren't told about (above).
Contribution interface 4 lets a
module's `prepare` default `dirs` entries at add. `moxi install projects` again is the
upgrade, and moves an older store to the current schema.

`moxi doctor projects` checks the store, each root (a missing one is a warning), two
roots naming one directory, rows whose kind no installed module declares, and each
module's part of projects.

## An agent's own folder

The launcher's New agent can give an agent a folder of its own: one press makes a folder
with the agent's name in the agents folder, adds it as a project of kind `agent`, and
saves the seat preset that starts there. The agents folder is the setting `agents_dir`
(`Agents folder` in Settings, under Projects; `moxi config set projects agents_dir PATH`).
`~` is the home folder on every system. It has no default: while it is not set, Moxi makes
no agent folder. Moxi makes the agents folder itself only when its last part is missing,
never its parents, so an unplugged drive or a mistyped path makes nothing.

What is made is a plain empty folder and its project's row. No `git init` runs, as
`moxi projects add --kind agent --create` runs it: an agents folder often lies inside a
repository, such as a notes folder, where a second repository hides its files from the
outer one. The questions other modules put at an add are not put, and a module's preset
answer is not acted on, since an answer writes to a repository of the project's own; the
other modules' defaults and the kind's checks still apply.

It is refused, and nothing is made, when the name can't be a folder's name on every
system, when a project's key is the name in any case or its root is the folder, and when
the agents folder already holds anything by that name in any case, an empty folder or a
file included: Moxi leaves what it didn't make alone. An agents folder that is a link to a
folder that isn't there, such as one on a drive that isn't connected, is refused too, and
`agents_dir()` says so before anything is tried. A failure after the folder is made
takes back what that press made; a folder with something in it is never removed.

A page server stopped between the writes can leave the folder, or the folder and its
project, with no seat preset. The next try with that name is refused, naming what is
there. To clear it, remove the project on the Projects page, then the empty folder.

## Promote

With the notes module installed, `moxi projects promote SLUG KEY` turns an inbox one-off
(a folder of notes for work with no project yet, `moxi notes inbox list`) into project
KEY, and moves its folder to the project's notes folder. It moves the folder and never
copies it.

```sh
moxi projects promote sketch gardening                                  # a topic
moxi projects promote sketch alpha --kind project --root ~/code/alpha   # code
moxi projects promote sketch alpha --kind project --root ~/code/alpha --create
```

- **A topic**, the default kind, is a subject with no code. Its root and its notes folder
  are one folder under the notes' `topics` folder, and the move makes it, so a topic
  takes neither `--root` nor `--create`.
- **Any other kind** needs `--root DIR`. Its notes folder is the one notes computes for
  DIR (`~/code/alpha` gets `code/alpha` under the notes root, and under your prefix if you
  set one), stored as the row's notes root, so a later move of the code keeps its notes.
  `--create` makes DIR first, as `add --create` does, and is refused for a git repository
  inside the notes root.

Promote checks everything `moxi projects add` checks, and refuses before anything is made
or moved: no such one-off, a notes folder that already exists (it never merges two
folders), or a root notes gives no notes folder (outside your home, say). A move that
can't be made, across file systems for one, moves nothing and adds no row. If the row
can't be written after the move, the folder is moved back, and a root `--create` made
stays. Exit codes are `add`'s: 1 an error, 2 usage, 3 refused, 75
the store stayed locked.

## The page

With the `ui` extra (`moxi-ui`, the browser UI shell), projects has a page in the shell, at
`/m/projects/`. Each change on it runs the same code as the `moxi projects` command you
would run in a terminal, and refuses where that command refuses, before it makes anything.

- **The list.** A page header (`Projects`, counts of projects, missing folders, rows
  needing attention and folded rows, and `Add a project`) over a boxed table with columns
  Project (plain status mark and key), Folder (in `~` form), Kind, Status (what other
  modules report of it; see Facts on the Projects page), Last active, the closed row's
  act (`Change folder` when the folder doesn't exist), and the row's chevron. Under 960 px
  of box Kind drops first, then Folder (both stay readable in the opened row), and at
  720 px and under each row is a stacked card with its column labels. A folder that
  doesn't exist or a failed report draws as the row's problem line under it. With a module
  that knows when each project was worked in, projects with bad news come first and the
  rest follow by latest activity; without one the list is by key, and bad news stays on
  its row. Past twelve projects the toolbar adds a find field (by name or folder; `/`
  focuses it), a `Kind` filter when the list holds more than one kind, and a boxed
  `Earlier` fold for the projects not used in 30 days, which only a module that knows all
  activity can say. Its times and day words follow the core's time zone and clock
  settings, as the CLI's do. Each row of the projects and of `Earlier` has ui's
  `<moxi-ui-pin>` beside its name, `Pin` or `Pinned`, named `Pin <key>` or `Unpin <key>`,
  which pins the project to the front of Home's Projects row; `Pin` shows while the row is
  hovered or holds the focus, and always on a device without hover. A press on it neither
  opens nor closes the row. Pinning changes Home's row, not the list's order; the folders
  that are no project and a removed project's line have none. A pin's key is the project's
  key, and ui's pins hold keys of at most 300 characters, so a project whose key is longer
  can't be pinned: its row has no control and works as any other.
- **Reading.** The page reads its list when it opens, when its tab is shown again, after
  each change and on `moxi-projects-changed`; a read still out after 400 ms shows
  `Reading…`. While the page server isn't answering, the last list stays, dim and with
  no acts. A store that can't be read, is too new or stays locked shows its reason and
  fix, and no rows.
- **Addresses.** `/m/projects/open/<key>` opens a project, `edit/<key>` opens it with the
  Edit panel, `remove/<key>` with its remove step, and `add` the Add panel. A key is
  matched ignoring case; one that names no project opens the list with a line saying so.
  Opening and closing rewrite the address without a new history entry, so Back leaves the
  page.
- **An opened project.** One labelled row each: what other modules report with a rank (a
  failing service, say) first; `Folder`, its folder and kind, or that it doesn't exist,
  with `Change folder`; `Agents`, who leads, whether the lead is running where a module
  can say so, and who else works there; the other modules' rows; and `Notes`, while the
  notes module is installed. Under `Folder`, `GitHub` shows the repo the root's `origin`
  names (see Keys, roots and agents), a link to it on github.com that opens in a new tab;
  with none there is no row. The page asks for it only once the project is opened, apart
  from the list, so the list never waits on git and the row comes when git answers. A module's row links to that module's page. The foot holds
  `Edit` and `Remove`, and, with launcher installed, `Start a session`, which opens
  Home's box on that project (`/m/ui/box/project/<key>`) and applies no preset. Without
  launcher, and on the phone, where Home seats no box, the link is absent.
- **Folders that are not projects.** With a module that knows where you worked, the
  folders it says you worked in that no project holds show under the list as `Not a
  project` (`Worked in this week` when there are no projects yet), one line each, newest
  first, with `Add`, which opens the Add panel with that folder and its name filled. Five
  show, then how many more there are, with `Show`.
- **Add.** `Add a project` opens a panel at the window's right. Give the folder first, in
  full or starting with `~`; the panel says what is there: whether the folder exists and
  is a git repository, whether it is a project's already, inside one or a worktree of
  one, or that nothing is there yet, with `Create the folder` (`Create the folder and run
  git init` for a kind that makes a repository; hidden for a kind that refuses to make
  its root). The name fills from the folder's last part until you type one; it can't be
  changed later, since everything other modules file under the project is filed by it.
  `More` holds the kind, the lead and, with the notes module, the notes folder. The page
  gives `git init` and the first commit 20 seconds together, so its answer arrives inside
  the shell's deadline; the terminal's add gives them 30. A create that made no first
  commit says why among the add's warnings (see A root `--create` makes). If the shell's `PATH` has no git, a create is refused and
  the answer says how to fix it for good: set `PATH` in the service manager's environment
  and run `moxi ui stop`, or run the add in a terminal. When an add's answer is lost, the
  page reads its list again and says the project may have been added.
- **Home's Add project form.** Questions from installed links appear below `More settings`
  for the folder, name, kind and lead you've entered; one asked yes or no with a suggested
  answer is a tick box. If you press Enter or `Add project`
  before the questions appear, the form shows them and focuses the first. Press again to
  send your answers. If the preview fails or the kind supplies the folder during the add,
  the form can add the project and lists any unasked questions afterward.
- **Browse.** Home's add form has `Browse` beside its parent folder, or the folder of
  one you already have. It opens a panel
  inside the same dialog, listing the folders in your home folder: folders alone, never a
  file, with hidden ones left out (a name starting with `.`, and on Windows one marked
  hidden or system, on macOS one flagged hidden), by name, at most 200 with how many more
  there are. A folder opens on a press, the path above it goes back up, and `Use this
  folder` puts the folder shown in the box Browse is beside. Every part of it works by keyboard; Escape or `Close` shuts the panel alone. Paths
  show as your system writes them (`C:\Users\you\code`, `\\server\share\work`,
  `/home/you/code`). Browse lists only under its roots: your home folder, then each folder
  of `browse.roots`, in its order:

  ```sh
  moxi config set projects browse.roots --add /srv/work
  ```

  A path with a `..` part, and one outside every root, is refused, links resolved first,
  so a link or a Windows junction out of the roots is refused, and left out of a list. A
  root that isn't there or can't be read shows with its path and says so, and a root or a
  folder that doesn't answer in time, on a mount that hangs, says so rather than hold the
  page, while every other root still lists. Browse only reads: it
  makes no folder. The phone, which has no add form, can't reach it.
- **Edit.** `Edit`, or `Change folder`, opens the same panel over the project: its folder,
  kind, lead, the agents who also work there (each with `Take off`, and a field to add
  one), and, with the notes module, its notes folder; the name stays as it is. `Save`
  sends only what changed, in an order the lead rule allows: the agents taken off, then
  the fields (`moxi projects set`), then the agents added (`moxi projects agents`). The
  first refusal stops it, and the panel says what was saved before it.
- **Folders and `~`.** A folder must be an absolute path, or start with `~/` (`~\` too on
  Windows), or be `~` alone: the page expands `~` to the home folder only once it has
  found the shell's home is your terminal's (below), so `~` means what it means in your
  terminal. It refuses a relative path, `~user`, and a `~` path while nothing places the
  home.
- **Kinds and contributions that won't load.** A contribution that won't load, or a kind
  that is blocked, is named in a dim line under the panel's `Kind` until it is repaired
  or uninstalled. While a module's contribution won't load, a remove is refused, and so
  is an add or a kind change to a kind no module that loads declares, since it may be
  that module's; any other add goes ahead without it, and the panel shows a warning beside
  the success: which module was skipped, that its defaults and checks were not applied,
  and the fix (repair it, or `moxi uninstall` it). `moxi projects add` prints the same
  warning on one line to stderr and exits 0. A blocked kind can't be added or set.
- **Remove.** Remove asks once, in a step under the opened project: what goes (the
  project's entry in Moxi) and what stays (its folder and every file in it, its notes
  folder, and what other modules keep of it), and nothing is sent until you press
  `Remove from Moxi`; Cancel sends nothing. Before that the page reads what would refuse
  the remove now (associated agents, with `Edit`, and each module that still holds the
  project, with its sentence and its page), and while anything does the button is off.
  Removing deletes nothing on disk, only projects' row: the project's row becomes one
  line saying so, with `Add it back`, which adds it again as it was. The remove is an
  ordinary act, not one the shell's sheet confirms: the step is the confirmation, and
  every remove is still refused while anything holds the project. Each press carries a
  job of its own, under which the outcome is kept in the store for a day, so the same
  press sent again, two sent at once, or one sent again after the page server restarts,
  all get the first answer and act once. When an answer is lost, the page reads the
  outcome kept under its job. A store newer than this version of projects reads, an
  unreadable or locked one, or none yet, is answered at once, and nothing is written.
  `moxi projects remove` in a terminal keeps nothing. A remove also clears what is kept
  under the project's key (above); what it could not clear comes back in that one
  answer's `warnings`.
- **The page writes only where your terminal does.** When you type a `moxi` command in a
  terminal of your own, Moxi records the environment variables that place its folders
  (projects records nothing itself; `moxi paths moxi` names the file). Before every
  change, the page places each folder the change reads or writes twice, once from that
  record and once from the shell's environment, and refuses while any differs: the store
  file, your home folder, and for an add, a set or a remove the data, state and config
  folders of each module that contributes to projects (services' and notes', say). It
  refuses too while nothing is recorded yet. The refusal names what differs, the variables
  to set for the browser shell and their values in your terminal, where to set them so
  the shell has them at every login, and the step that restarts it; or run the command in
  a terminal. The same line shows dim above the panel's button and the remove step's, and
  the list still reads. Commands in a terminal never refuse over the record. The check is
  ui's, so the page needs a `moxi-ui` that offers it; with an older one every change is
  refused with the step that updates it.

### Components

On the desktop Home layout, projects announces a `home-projects` section
(`<moxi-projects-home-projects>`, `home_as: "projects"`): one row of as many project tiles
as fit the column: the pinned projects first, in the order they were pinned, then the rest
by last activity (reading launcher's `/api/running` and one page of `/api/launches`
optionally when launcher is installed, and falling back to projects' own time without it),
with `All N projects` (opening the Projects page) and
`Add project` (opening the add form in a modal dialog). Each tile opens its project on the
Projects page (`/m/projects/open/<key>`). With no projects yet it shows `No projects yet`
and `Add project`. A pin is ui's: of the kind `project`, its key and label the project's
key, kept with the shell's other pins and heard on the topic `ui.pins`, so a pin made in
another tab moves the tiles at once with no other request. A pin of a project that isn't
there, one removed say, draws nothing and stays. The row's first tiles wait for the pins at
most 500 ms after its own read, so they don't change places as the page opens.

Other modules' pages can place three of projects' parts with the shell's `place()`, from
`/m/ui/client.js`:

| Component | Element | Attributes | What it shows |
| --- | --- | --- | --- |
| `home-projects` | `<moxi-projects-home-projects>` | — | Home's Projects row: tiles by last activity, link to all projects, and Add project |
| `picker` | `<moxi-projects-picker>` | `kind` | the projects, each by key with its root, to choose one |
| `card` | `<moxi-projects-card>` | `key` (required) | one project's key, kind, root, lead and associated agents |
| `add` | `<moxi-projects-add>` | `kind` (the kind it starts with) | the add form: a new folder by its parent and name, or one that exists by its path (each with Browse), and More settings |

```js
import { place } from "/m/ui/client.js";

const picker = await place(host, "projects", "picker", { kind: "agent" });
picker?.addEventListener("moxi-change", (event) => use(event.detail.key));
```

When you choose a project, the picker sends a `moxi-change` event that bubbles and is
composed, so it crosses shadow roots, with the detail `{key}`. The key is all it sends:
the root is only shown, and never goes back to the host. Each component reads its
attribute once, when it is placed; place a new one for another kind or key. After a
change that was made, or may have been, the add form and the page send
`moxi-projects-changed` on the document, and every placed picker and card reads its
route again.

## Facts on the Projects page

The Projects page shows what other modules know of each project (what runs there, its
cost, a service that failed) without naming any module. Each module adds its facts by
announcing a component named `project-facts`; the page places every installed module's
one and draws what each reports. This section is that contract, version 1.

### The rules

1. **Its own interface.** A module's facts reach the page only through its own
   `project-facts`, which reads only its own module's routes and topics, never another
   module's (the shell's module list included), and words its facts itself. It re-reads
   on its own schedule and on its own module's topics. A module installed or removed
   reaches it only as the page placing or removing it.
2. **Its module's own judgment.** Where the module judges a row (a verdict, a state, a
   status), the component reports that judgment, in words a table of its own maps it to,
   and never works it out again from the raw fields beside it. Whenever the module can't
   say (the answer's `state` is not `up`, it has a `problem`, the read failed, or the row
   carries no judgment the table maps), that piece is absent: `null` for the whole
   report, or that part left out. A judgment the page needs and the module doesn't give
   is added to the module, never guessed in the browser.
3. **A fact lives only as long as its read.** Every fact comes from its route's last
   successful read. A read that fails, is refused, or answers a `state` other than `up`
   drops exactly the facts that route fed, and the component reports again at once
   without them (`null` when nothing is left). Its next good read puts them back.
4. **A joined phrase is true by construction.** A phrase that needs two modules' facts is
   one part from each, joined by the page only where they agree. A part that says whether
   something holds carries it as a typed field the page compares without reading words
   (`runs`, under Agents below). Where two reports disagree, neither half is drawn. There
   are two joined phrases: the phrase after an agent's name, and a running line's turn
   word (`· working`, under Live below).

A component that is missing, failing, hung or late draws nothing of itself and changes
nothing else on the page.

### The component

```python
COMPONENTS = {
    "project-facts": {"script": "project-facts.js", "title": "Sessions",
                      "doc": "What sessions knows of each project",
                      "contract": 1, "place": "inline",
                      "attributes": {"projects": {"type": "string"},
                                     "open": {"type": "string"}}},
}
```

`contract: 1` there is the shell's placement contract, not this one; this one's version
is the report's `version`. The page reads the shell's module list when it opens and again
on the `ui.modules` topic, and places every present module's `project-facts`, in
module-name order, in one hidden host. A module listed twice, or whose component the
shell won't place, is skipped. When the list changes, the page places the components of
modules now present and removes those of modules gone, with their reports; a component
already placed is left as it is.

It is given two attributes, and watches both:

- `projects`: JSON, `[{key, root, lead, associated}]`, every project the page holds, each
  root absolute. Set when the component is placed, and again whenever a key, root, lead
  or associated agent changes or a project is added or removed.
- `open`: the key of the project opened on the page, or absent. Set whenever that
  changes.

**When it reads.** Only while it is connected and the document is visible. It starts its
reads and subscriptions on connect and stops all of them on disconnect (another page
placed), pauses its timers while the document is hidden, and reads once when it shows
again.

**What it may not do.** Read anything of another module's, act, draw anything visible
(its host is hidden), or work its module's judgment out again. Its words are its own
page's words for the same fact.

### The report

The component dispatches a bubbling, composed `moxi-project-facts` event whenever what it
would say changes. Each report replaces that module's last one whole; `null`, or none yet,
is nothing to say.

```js
this.dispatchEvent(new CustomEvent("moxi-project-facts", {
  bubbles: true, composed: true,
  detail: {
    version: 1,
    order: 20,
    activity: "all",
    gathers: "sessions",
    projects: {
      alpha: {
        at: 1763221740,
        parts: [{ text: "", count: { one: "active recently", many: "active recently" },
                  claims: ["claude/0f3c…"] }],
      },
    },
    folders: [{ folder: "/home/me/code/finch-scripts", at: 1763218800,
                parts: [{ text: "2 sessions this week" }] }],
    more_folders: 0,
  },
}));
```

| field | what it means |
|---|---|
| `version` | `1`. A report with any other is refused whole. |
| `order` | A whole number from 0 to 999: its parts, lines and sections sit in this order, lower first. A missing or wrong one reads as 500. |
| `activity` | Optional. `all`: its `at` covers every record it has; `window`: only some, such as what runs now. A component that reports `at` is an activity source. |
| `gathers` | Optional. What it gathers under a project (`sessions`, `cost`), for the empty list's sentence. |
| `projects` | By key, exactly as given in `projects`. Each: `at`, epoch seconds of the newest activity it knows there; `parts`, its phrases for the row's second line; and for the key in `open` only, `sections`, `agents` and `stays` (Remove's `Stays` lines). |
| `folders` | Optional. Folders, as absolute paths, that no project holds: `{folder, at, parts}`. |
| `more_folders` | Optional. How many folders it knows past those it lists. |
| `live` | Optional. By claim, at most 100: what it says of each session it can read, `{in_turn, state}`. It names no project. |

The types the fields use:

```ts
Part = { text: string; heavy?: boolean; warn?: boolean; rank?: number; claims?: string[];
         count?: { one: string; many: string; after_one?: string; after_many?: string } }
Section = { label: string; rank?: number; lines: Line[];
            link?: { text: string; module: string; route: string } }
Line = { parts: Part[]; claims?: string[]; runs?: boolean }
Say = { runs: boolean; state: string; where?: string }
Live = { in_turn: boolean; state: string }
```

`Part` also takes `idle_only?: boolean`.

- **`rank`** is Home's `needs` scale (10 someone is blocked on you, 20 something waits for
  you, 30 something is broken, 40 something will run out). A ranked part leads its row's
  second line, lower rank first, and lifts the row above the order by activity while some
  component gives some project an `at`; with none (a component that says `activity` but
  gives no project an `at` counts as none) the list stays by key and nothing rises. A ranked
  section moves to the top of the opened project. Without a rank, in `order`.
- **`heavy`** is weight only. On a row whose folder doesn't exist, the page's own heavy
  words and their fix lead line two, and the heavy parts follow the fix in the text
  colour at normal weight. **`warn`** is a warning: the text colour at normal weight,
  after the ranked parts and before the rest; it doesn't lift the row.
- **Counted parts and claims.** A part with `count` is drawn as a number and words: the
  page counts its `claims` that no part or line of a lower `order` on the same project
  already claims, and writes `<n> <one|many>`; in a section, after lines, `after_one` or
  `after_many` (`3 more this week`). A count of 0 is not drawn. Two modules that see the
  same session never count it twice. Its `text` may be empty.
- **A claim** names one session: `<harness>/<session id>`, the harness as Moxi spells it
  (`claude`, `codex`) and the id the harness writes for that session (Claude Code's
  session id, Codex's rollout id). A claim that names no session yet (a launch with no id)
  starts `request/`, which is no harness, and so matches no other module's.
- **`at`** is epoch seconds, a number. A component whose own time is in another shape
  turns it into epoch seconds, and leaves `at` out when it doesn't parse. The page says a
  project or folder was not used only while a component with `activity: "all"` has
  reported; a `window` source can make a row newer, never unused.
- **Agents.** `agents` says, for the open project's lead and associated agents by name,
  `runs` (whether this module says the agent runs now), `state` (its words for that) and,
  only with `runs` true, `where`. The page draws a phrase after a name only when every
  report that speaks of it agrees on `runs`: the `state` of the lowest `order`, then, with
  `runs` true, the `where` of the lowest `order` that gives one. Where they disagree it
  draws nothing. A `Say` with a `where` and `runs` false is refused.
- **Live.** A line's `runs` is its module's word that the line's session runs now; a
  part's `idle_only` says it holds only while that session is not in a turn (a `last
  active` time). A report's `live` says, by claim, whether a session is in a turn
  (`in_turn`) and its words for that (`state`). On the opened project the page joins them:
  a line with `runs` and exactly one claim, whose session every report's `live` that names
  it agrees is in a turn, is drawn without its `idle_only` parts and ends with the `state`
  of the lowest `order` saying so (`planner · headless · working`). A claim the reports
  disagree on, one that another line of the project's sections also claims, or one the
  line's own report claims on another project too, is left as given. `live` claims
  nothing and counts nothing: no count, `agents` phrase or `stays` line changes, and the
  closed row draws no turn word. A page that doesn't know these fields draws the lines as
  given, and a component that doesn't send them has nothing joined to it.
- **Sections** with one `label` from two modules are one row: lines in `order`, the first
  `link` in `order`, the lowest `rank`. A link is drawn only while its `module` is
  installed, and a press is `navigate(module, route)`.
- **Folders** with one `folder` from two modules are one row: parts in `order`, `at` the
  newest. Only an activity source may give a folder an `at`; the page drops `at` from a
  report with no `activity`, and shows a folder only once some report gives it one. It
  adds the largest `more_folders` of any activity source to the folders it holds past
  those it shows.

**What the page refuses.** Another `version` (the whole report); a key it did not give, or
an agent that is not the open project's; a field of the wrong type; a text over 200
characters; more than 8 parts on a row or a line, or 6 lines in a section; `sections`,
`agents` or `stays` on a project that isn't open; a `live` of more than 100 sessions (the
whole of it). A refused field is dropped and logged
once per module to the console, and the rest of the report is used. Keep a report inside
these caps: end a section's last line `<n> more` when there is more to say.

**Late, slow and fast reports.** The page draws without waiting for any component. It
applies reports at most once per animation frame, so reports that arrive within one frame
are drawn together, and a component that reports in a tight loop re-sorts the list at
most once a frame.

**Cost.** While the page shows, each placed component keeps its module's page server
alive with its reads, each within the memory its page declares. Each page server stops
after its `idle_s` with nothing reading it.

The project's own facts (its folder, kind, agents' names, notes folder and a missing
folder) are projects' and don't go through the contract.

## In the chat apps

With the `connector` extra (`moxi install projects --with connector`), projects gives the
chat apps signed in to Moxi's connector three read-only tools over the projects you name:
`list_files`, `read_file` and `search_files`. The extra brings the connector and secrets
with its personal-data set, which redacts every text the tools return.

Name the projects the chat may read in projects' config, one key at a time:

```sh
moxi config set projects chat.read --add alpha
moxi config set projects chat.read --remove alpha
```

`chat.read` ships empty, so nothing is open until you add a key. A project's folder is its
root in projects' list (`moxi projects add`); config names only which keys the chat may
read, and no root's location reaches the chat. Every key is read at each call, so a
change reaches the next call with no restart. Opening a project opens it to every sign-in
and key the connector has; the connector's `tools.withheld` closes the three tools to all
of them.

```toml
[chat]
read = ["alpha", "website"]

[chat.blocked]
alpha = ["data/", "*.sqlite", "fixtures/private/*"]

[chat.unblock]
website = ["dist"]
```

**Blocked in every project.** A dot name (`.git`, `.env`, `.venv` and every other), a key
name (`id_rsa`, `id_dsa`, `id_ecdsa`, `id_ed25519` and their `_sk` forms, `*.key`,
`*.kdbx`, `*.tfstate`, `*.tfstate.backup`, `*.tfvars`, `*.ovpn`), a dependency folder
(`node_modules`, `__pycache__`, `site-packages`, `venv`), a build-output folder (`dist`,
`build`, `target`), a path secrets keeps out (`auth.json`, `.env*`, `*.pem`,
`credentials` and the rest of its list), a name the chat redaction would change, and a
file with a second hard link. Case and Unicode normalisation are ignored, so
`Node_Modules` is blocked as `node_modules` is.

**`chat.blocked`** maps a project key to globs blocked on top of those. A glob blocks a
path when it matches the path or any folder above it: `data/` matches only a folder (and
everything in it), a leading `/` anchors it at the project's root (`/build` is the top
`build` folder, not `src/build`), a glob with no `/` matches a name anywhere (`*.sqlite`,
`secret`), and any other matches the whole path from the root (`config/prod.yaml`). Case
is ignored. **`chat.unblock`** maps a project key to the dependency or build-output
folders the chat may read in that project; it never lifts a dot name, a key name or a
secret path.

Every entry takes effect, is refused by `moxi config projects check`, or is warned by the
`projects` row of `moxi connector status` and `moxi doctor connector`: a glob no path
could match (`./x`, `a//b`, `/~x`), one over 200 characters, or two keys naming one
project in different case are refused, and while the config fails its check every tool
refuses; a key naming no project, a project whose root doesn't resolve, or a project
whose root neither holds nor lies in a served one is warned, since its globs block
nothing then.

**Nested projects.** A file under the roots of two projects is read only when neither
blocks it, whichever project the call names, judged on its path below each root. A block
you write for an inner project holds through the outer one, even when only the outer is
open. A served project whose root lies in a folder another project blocks serves nothing,
and the row warns. So does a `chat.unblock` name the outer project still blocks: it lifts
nothing below the outer root.

**Roots.** A project is served only when its root, with `~` expanded and every link
followed, is a local folder that exists, isn't a drive or file-system root, isn't your
home folder or a folder holding it, and has no part starting with `.` and no path secrets
keeps out. A root in a per-user app folder (`AppData` on Windows, `~/Library` on macOS)
is served with a warning: such folders hold app settings and tokens no default names.

**The tools.** `list_files` with no project lists the open projects by key; with one it
lists a folder, 200 entries a page, and refuses a folder of over 10,000 entries.
`read_file` reads a text file of at most 2 MiB, redacted whole, then a page of 400 lines
and 40,000 characters, each line cut at 4,000. `search_files` takes one to eight whole
words, folded as notes' search folds them, walks each open project for at most 6 seconds
and confirms hits on their redacted text for at most 16, ranking path hits first, then the
newest. PDFs and other binary files are refused. Every tool runs at most two calls at
once and 20 seconds a call.

`chat.blocked` governs these three tools only. notes' `read_note` reads the notes root
under notes' own rules, so a file a project blocks but that lies under the notes root can
still reach the chat through notes' tools. The connector's `docs/security.md` says what
crosses the door.

## Install

Linux, Python 3.12 or later, and [uv](https://docs.astral.sh/uv/); `git` for
`add --create`. projects also has macOS and Windows code, which the repository's CI tests
without gating and nobody runs yet: treat both as untested.

```sh
uv tool install moxi
moxi install projects
```

The first line installs Moxi's core, which provides the `moxi` command. The second
adds projects. The list at the end names the extras you can add, including `notes` for
`moxi projects promote`, `ui` for the page and `connector` for the chat apps' file tools.
Pass `--with ui` for the page or `--all` for every extra.
The repository's README, at [CodeManEthan/moxi](https://github.com/CodeManEthan/moxi),
covers the `moxi` command and lists the other modules.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-projects-v0.1.6/packages/projects/LICENSE).
