# Changelog

## Unreleased

- If you press Enter while Add project is still getting ready, the first question
  takes focus when it appears, unless you've moved on.
- If Add project shows new questions while it checks the folder, you can answer them
  before you press Add project again.
- Project names in the Projects table use the Project column's width instead of reserving
  room in the flow for the hidden Pin control; showing Pin on hover or keyboard focus
  keeps the row's height and the name's place unchanged, and on devices without hover Pin
  stays in the flow beside the name.
- Home's Add project form puts the cursor in the first question when a press shows the
  questions, once that question is on the screen. Clicking somewhere else, typing,
  closing the form, or the form moving on to a different question leaves the cursor
  where you put it.
- The Projects list's last card takes the frame's rounded bottom corners, at any width,
  so an open last card no longer paints over the frame's bottom edge.
- The add form keeps controls in place during a click when a background update comes in.
- Home's add window no longer closes at the hand-over (`moxi-projects-added`): the form
  sends `moxi-projects-add-ended` once per add, when everything the press started has
  ended, an add with no answer included, and the window closes then unless there are
  lines to read. While the GitHub repo is made it says so, its fields are off and Cancel
  reads Close. Escape, a click outside or Close hide it at once; the repo is still made,
  and the outcome shows under Home's Projects heading with a Close button.
- Home's Add project form has `Also make a GitHub repo for it`, off unless ticked, shown
  only while `gh` is signed in to github.com and there is a Git repo to connect. Ticked,
  `Private` is picked and `Public` is one click; with `Public`, a second tick, on at
  first, switches on the check for keys and private names, while a package offers it. A
  name the account has already holds the add. The repo is asked for after the add, and
  the form says what came of it, the command for what was left included.
- The page server can make a project's GitHub repo with `gh`, on github.com only:
  `GET /api/github-account` gives the account `gh` is signed in to, or null,
  `GET /api/github-name` whether it has a repo of a name, and `POST /api/github-create`
  makes ACCOUNT/NAME, private or public, and connects the project's folder as `origin`
  without pushing, within 25 seconds, telling a refusal, a repo made but not connected,
  no answer in time and a folder connected already apart. `gh` is found on the server's
  PATH or the recorded terminal's, and runs off a locked desktop keyring. A link module
  may offer `mark_public(project, github)`, which the act calls for a public repo when
  asked, to switch on the module's check there.
- The doc line of `packages.left_out_by_project` and the README say that Moxi's launcher
  reads the list at each launch, resume and relaunch in the project, and that an agent
  started without the launcher is still told about every package.
- Edit on the Projects page lists which packages the project's agents are told about,
  rounds among them, ticked unless the project's list leaves it out, and says that it
  counts from an agent's next start and that an agent started without Moxi's launcher is
  still told about all of them. Save reads the list again and writes it with only the
  ticks changed on the page changed in it, so the names the page doesn't show, and one
  another page changed meanwhile, stay as they are; a list it can't read again it doesn't
  write, and says so. `/api/packages` gives that whole list as `left_out`. A remove
  that couldn't clear what a package kept under the project now shows each warning under
  its line.
- Home's Add project form has, under More settings, which packages the new project's
  agents are told about at a start: one tick box per package that has a text there, with
  the words ui's page shows for it, every one ticked at first. A package that asks its own
  question on the form isn't repeated in the list. An add from a page opened at your own
  terminal writes the boxes left unticked into `packages.left_out_by_project`, with
  `rounds` when rounds' question is answered no; a list it can't write leaves the project
  and says so.
- Home's Add project form opens on `A new folder`: the parent, filled from
  `projects_dir` and changed for one project or saved with `Make this my default`, and
  one `Name` that is the folder's and the project's. It says when the parent will be made
  too, when the new folder is there with files in it (`Use that folder` goes over to it),
  and when a name can't be used or is taken. A folder you already have takes its folder's
  name, or the one under `A different name in Moxi`. A question asked yes or no with a
  suggested answer is a tick box.
- In Home's Add project form, a folder you already have that isn't there stops the add
  with `That folder doesn't exist. Make it?`; `Make it` makes it with its Git repo, after
  showing the questions for a made folder. A kind whose folder Moxi may not make asks you
  to make it first, and a folder that didn't answer goes ahead as before.
- Home's Add project form has `Lead agent` right under the name, filled with the
  project's name and `-lead` until you type in it; cleared, it stays empty. The prefilled
  lead's questions show before anything is sent, as a typed lead's do.
- On a page 720 px wide or less, the Projects list's first card takes the frame's
  rounded top corners, so an open first card no longer paints over the frame's top edge.
- A project can keep the packages its agents aren't told about: the setting
  `packages.left_out_by_project`, a table from a project's key to package names, empty as shipped.
  Only the operator changes it: an agent's `moxi config set` of it becomes a request
  (`CONFIG_FENCE`), and the page server's new `POST /api/packages-set` takes a project's
  list only from a page opened from the operator's own terminal. `GET /api/packages`
  lists the packages that have a text at an agent's start, with their summaries and
  whether a project's agents are told about each. The API gains interface 5,
  `packages_left_out(key)`.
- Removing a project takes its entry out of `packages.left_out_by_project`, and a link module may
  offer `on_removed(project)` to let go of what it keeps under the project's key. When
  either fails the project is removed all the same, and the answer names what stays and
  the command that clears it: `warning:` lines from `moxi projects remove` (`warnings`
  with `--json`) and `warnings` in the answer of the page's remove.

- A repository `moxi projects add --create`, the page's create or `moxi projects promote
  --create` makes gets one empty first commit, `First commit`, so a build can start in
  it at once. It is made under your own Git name and email, never a guessed one, and
  unsigned; `git init` and the commit share the create's time limit. Without a Git name
  and email, or when the commit fails, the add still succeeds and one warning names the
  command that makes the commit.
- The setting `projects_dir` (`Projects folder`, no default) names where a new project's
  folder goes. The page server gives it back at `GET /api/new-folder`, with the home
  folder and the system's path separator, and saves one sent to `POST /api/projects-dir`,
  after the comparison with your terminal. `/api/folder` gains `is_empty`, whether the
  folder holds nothing.
- Show link questions for the typed lead in Home's Add project form and send the
  answers when you add the project.

- Preview questions for the typed lead in the Projects Add and Edit panels. Show any
  unseen questions before the form writes, and keep Edit open when the save has a
  warning, note or unasked question.

- Let project links opt into questions after a set. The page can preview questions
  with a project key, a lead and the fields that would change, and send answers on set.

- Give Projects doctor warnings plain problem sentences and separate the
  instructions from the commands. Add a short module summary.
- Keep Home's Projects cards visible while the section refreshes after it is moved.

- The Projects table gives short names and their pins room on one line in wider fonts.
- The Projects table keeps short project names on one line beside the pin, including
  when the pin appears on hover or keyboard focus.
- Home's Projects row puts the pinned projects first, in the order they were pinned, then
  the rest by last activity as before; the pins are ui's (kind `project`, the key as key
  and label), heard on `ui.pins` with no request of their own. Each row of the Projects
  page's list and of `Earlier` has `<moxi-ui-pin>` beside the project's name.
- On narrow screens, an opened project's row link moves below the text when it would
  leave less than 180 px for the text.
- An opened project's labels sit in a 96 px column that keeps 8 px clear of the row's
  words, so a label such as `Agents here` no longer touches them; a longer label wraps.
  The foot and the remove step line up with the wider column. Under 720 px nothing
  changes.
- An agent's own folder: the setting `agents_dir` (`Agents folder`, no default) names
  where a new agent's folder goes, and interface 4 of the API adds `agents_dir()`,
  `make_agent_project(key, *, from_page=False)`, which makes the folder under the agents
  folder and a project of kind `agent` at it together (no `git init`, no questions put),
  leaving nothing when it fails, and `take_back(made)`, which undoes one, returning a
  sentence for each thing that stays.
- The Projects page now uses the shared UI kit: a page header (`Projects`, counts and
  `Add a project`), a toolbar for the find field (`/` focuses it) and `Kind` filter past
  twelve projects, one boxed table (`Project`, `Folder`, `Kind`, `Status`, `Last active`,
  `Change folder` for missing folders, and each row's chevron) with plain status marks,
  problem lines under rows in trouble, a boxed `Earlier` fold, a boxed `Not a project` /
  `Worked in this week` table, failure notices, empty state, and stacked cards with
  column labels on narrow screens.
- The add form (`<moxi-projects-add>`, Home's Add project) gains `Browse`: a panel inside
  the same dialog that lists the folders under the home folder and each folder of the new
  `browse.roots` setting, folders alone with hidden ones left out, at most 200 by name with
  how many more, and fills the folder and the name from the one picked. It reads the new
  `/api/browse`, which refuses `..` and paths outside its roots once links and junctions
  are resolved, says a root that is gone or can't be read, answers within 1.5 s on a folder
  that hangs, reads each root on threads of its own so one that hangs holds up no other,
  writes nothing, and isn't reached from the phone.

## 0.1.6 (2026-12-24)

- Home gains a `Projects` section (`home-projects`, `home_as: "projects"`): one row of as
  many project tiles as fit the column, ordered by last activity (running sessions from
  launcher's `/api/running` and recent launches from one page of `/api/launches` when
  launcher is installed, falling back to projects' own time otherwise, with subtitles
  `N running`, `last used <date>`, `changed <date>` or `added <date>`), linking each tile
  to `/m/projects/open/<key>`, with `All N projects` and `Add project` (opening the add
  form in a modal `<dialog>`). Needs the `moxi-ui` released with it for the desk sections.
- The `Add a project` component (`<moxi-projects-add>`) puts the folder first (existing or
  a new folder to create, with the empty-folder hint for kinds whose module may supply the
  root), fills the name from `/api/folder`'s checked key (and says when that key is taken)
  until someone types in the name field, and folds kind, lead and notes folder under
  `More settings`.
- A project's GitHub repo, `github`: the `owner/name` that the `origin` remote of the
  root's own git repository names, asked of git each time and never stored. `moxi
  projects show` prints it as a `github` row (`none` for none) and `show --json` carries
  it, a string or `null`; the Projects page's opened project shows it under `Folder` as
  a link to the repo, read apart from the list (`GET /api/github`) within 7 seconds, so
  the list never waits on git. A root below the top of another repository's work tree
  names none. It reads remotes with the core's `moxi.github`, so it needs the core
  version that has it; with an older core, `github` is always none.
- `--create` makes the repository in the new root whatever `GIT_DIR` and git's other
  variables say in the shell; with `GIT_DIR` set, `git init` went to that repository and
  the root stayed without one. A `git init` that fails is quoted with all its words, up
  to 200 characters, not the first line alone, and one that was ended is said to be that.
- Each project row can hold named directories (`project_dirs` table at store schema
  version 3, migrated by `moxi install projects` and on the next write; version 1 and 2
  stores continue to read with empty `dirs`).
- `moxi projects add KEY --dir NAME=PATH` (repeatable) and `moxi projects set KEY --dir
  NAME=PATH` / `--no-dir NAME` set and clear named directory entries. Names follow the
  directory-kind spelling (lower-case letter, then lower-case letters, digits, `-` and
  `_`, at most 32 characters); `notes` is reserved while `notes_root` is its own field.
  Command-line `--dir` paths expand `~` and must be absolute; stored paths may be
  absolute or relative with no `..` part.
- Read API interface 3 adds `Project.dirs`, a read-only mapping of name to stored path
  (also included in `Project.as_dict()`, `--json` output and page responses with each
  value marked `path`).
- Contribution interface 4 lets a module's `prepare(fields)` supply default `dirs`
  entries (absolute or relative without `..`) at add.
- A migration the core refuses is shown with that refusal's own words, and exit 3, by
  `moxi projects`, by `moxi install projects` and by the page. A store a newer projects
  wrote still says to upgrade it with `moxi install projects`.

## 0.1.5 (2026-12-18)

- The `connector` extra gives the chat apps three read-only tools, `list_files`,
  `read_file` and `search_files`, over the projects projects' new config names
  (`chat.read`, empty by default), with per-project blocked globs (`chat.blocked`) and
  lifted dependency or build-output folders (`chat.unblock`). Dot names, key names,
  dependency and build-output folders and secrets' paths are blocked in every project; a
  file under two projects' roots is read only when neither blocks it. Every text is
  redacted with secrets' chat sets. projects' first config file, `moxi config projects`,
  holds the three keys; `moxi connector status` shows a `projects` row with what is
  served and every block that reaches nothing. The extra needs connector 0.1.2 and its
  provider interface 5.

- Every time projects shows now follows the core time zone and clock settings:
  `moxi projects show`'s `created` line (`2026-11-08 7:33 PM` or `2026-11-08 19:33`,
  where it printed the stored UTC stamp; `--json` keeps the stamp) and the page's
  `last active` and `not used since` words, which ui's shared formatter writes. A page
  time in another year now shows its year: `last active 2025-10-10 08:52` and `not used
  since 2025-10-10`, where it read `Oct 10 08:52` and `Oct 10`. projects needs moxi
  0.1.12 or later, and its page moxi-ui 0.2.9 or later.
- A project's key is checked by the core's portable-name rule (`moxi.names.portable_fault`),
  with the same refusals as before; `rules.DEVICE_NAMES` is the core's. projects needs
  moxi 0.1.12, the first release that carries the rule.
- The doctor's `notes root` row, given while notes is not installed and some project
  keeps a notes root, is now `off` where it was `ok`, and says so in a field of its own:
  `moxi doctor --json` writes `"needs": "notes"` on it. Its words are unchanged, and it
  still has no fix. projects needs moxi 0.1.10 or later.
- The package metadata names Linux, macOS and Windows as the systems CI covers.
- With launcher installed, an opened project's foot links `Start a session`, which opens
  Home's box on that project and applies no preset. `Edit` and `Remove` stay. Without
  launcher, and on the phone, where Home seats no box, the link is absent.
- `moxi projects add` asks the questions other modules offer about the new project.
  With a terminal on stdin and stdout and without `--json`, it asks each one, its
  suggestion the default. Without a terminal, or with `--json`, it asks nothing, turns
  nothing on, and prints a `not asked:` line per question naming the command that sets
  it later (`asked` in `--json`; the answers acted on are `answered`). A failing answer
  leaves the project added, with a warning naming the command to run. Modules ask through
  contribution interface 3, `questions(fields)` and `answer(project, key, value)`;
  projects reads interfaces 1 to 3, and `api.Question` is the question as read.
- The Projects page's Add panel shows those questions as fields under `Name`, each set to
  its suggestion, and sends the answers with the add. The page serves
  `/api/questions?path=`, the questions an add at a path would put; `/api/add` takes
  `answers` (`module.key=value`) and answers `asked`, the questions it didn't put. The
  `Add a project` block puts no questions and lists them as not asked. A question's key
  is a lower-case letter, then lower-case letters, digits and `_`.
- The facts contract has a second joined phrase. A report may give a line `runs` (its
  session runs now), a part `idle_only` (it holds only while that session is not in a
  turn) and `live`, by claim, `{in_turn, state}`, at most 100. On the opened project, a
  running line whose one session every report's `live` agrees is in a turn is drawn
  without its idle-only parts and ends with that word: `planner · headless · working`. A
  claim the reports disagree on, or one claimed by two lines, is drawn as given. The new
  fields are optional, so the contract stays at version 1.
- `Add a project` reads what is at the typed folder through moxi-ui's `readLater`, so the
  page root's `data-reading` mark counts that read from the keystroke until what it fills
  in is drawn, and a test's press waits for it. A user sees no change. The `ui` extra asks
  for moxi-ui 0.2.8 or later.
- With no project, `Add a project` sits under `No projects yet.` and the empty
  sentence under it. The sentence grows as other modules' facts report, and it used to
  push the button down a line, under a click that was already on its way.
- The page's `Reading…` line, while its first read is out, shows once that read has
  been out 400 ms in every browser. In Firefox it could stay blank until something
  else redrew the page, since the page checked the wait against `Date.now()`, which
  Firefox coarsens. It now takes the wait from moxi-ui's `WaitClock`, so the `ui` extra
  asks for moxi-ui 0.2.6 or later.
- The read API offers interface 2: interface 1 and `for_paths(paths)`, which answers the
  key of the project each path is in (or None) with one read of the store, by
  `for_path`'s rules. A module that calls it loads projects with `interface=2`.
- The page's `/api/projects` gives each project `exists` (whether its root is a directory
  now, null when the server can't say within 250 ms), and the answer `home` (the page
  server's home folder) and `notes_installed`. A root on a mount that hangs holds at most
  four of the page server's threads and never the list.
- The page serves `/api/folder?path=`, what the Add panel says under its folder field:
  the path with a leading `~` taken as the page server's home, whether it is a directory
  and a git repository (`exists`, `has_git`), the project it is in and how (`root`, `inside`, `worktree`), the
  key its last segment would make and whether that key is taken. It writes nothing.
- The page serves `/api/remove-check?key=`, what a remove would be refused with now,
  without removing: the associated agents, then each contribution's sentence, or the
  reason and fix of one that won't load, raises or answers out of shape. It gathers them
  all rather than stopping at the first. `Contributions.remove_check` gives the
  contributions' rows.
- The page's add and set take a root and a notes root starting with `~/` (or `~\` on
  Windows), or `~` alone, and expand it to the home folder once the terminal comparison
  has passed, so `~` means what it means in your terminal. `~user` and relative paths
  are still refused.
- The page's `/api/remove` is an ordinary act instead of a confirmed one, since the page's
  own step is the confirmation: its body is `{key, job}`, `job` 32 hexadecimal characters
  the page mints per press, and it answers the outcome at once instead of 202 with a
  status link. One outcome is kept per `job`, so a repeat or two presses sent at once
  answer the first. `/api/remove-status?job=` stays, for a lost answer.
- The README's "Facts on the Projects page" states the contract through which another
  module adds its facts to the Projects page: a `project-facts` component that reports in
  a `moxi-project-facts` event, version 1.
- The page lists each project as a row: its name, its folder in `~` form and its kind,
  at the right when it was last active and `Open`, and a second line only when there is
  something to say, such as a folder that doesn't exist, with `Change folder`. It places
  each installed module's `project-facts` and draws what they report, at most once a
  frame; with a source of activity, projects with bad news come first and the rest by
  latest activity, else by name. Past twelve projects it gains a find field, a kind
  filter (which replaces the old one) and an `Earlier` fold.
- The page has addresses: `/m/projects/open/<key>` opens a project, `edit/<key>` opens
  it for its edit, `remove/<key>` for its remove, and `add` the add; a key is matched
  ignoring case. Opening and closing rewrite the address without a new history entry, so
  Back leaves the page. It reads its list on opening, when its tab is shown again and
  after each change; a read still out after 400 ms shows `Reading…`. While the page server
  isn't answering the last list stays, dim and with no acts; a store that refuses shows
  its reason and fix. The heading, the lede, "Where this page acts" and `Read again` are
  gone: the shell's top line names the page.
- An opened project shows one labelled row each: the facts modules' sections with a rank
  first, `Folder` (its folder in `~` form and its kind, or that it doesn't exist, with
  `Change folder`), `Agents` (who leads, what the facts modules say of them, and who also
  works there), the other sections, and `Notes`; each section's link shows that module's
  page. Its foot holds `Edit` and `Remove`, which replace its old field list.
- `Add a project` opens a panel at the window's right instead of the old add form. It
  takes the folder first, with `~` or in full, and says what is there as you type:
  whether the folder exists and is a git repository, whether it is a project's already,
  inside one or a worktree of one, or that nothing is there yet, with `Create the
  folder`. The name fills from the folder's last part until you type one; `More` holds
  the kind, the lead and the notes folder.
- `Edit` opens the same panel over a project instead of the old edit form: folder, kind,
  lead, the agents who also work there and the notes folder. `Save` sends only what
  changed, the agents taken off first and the agents added last, so the lead can move
  onto an agent taken off in one save; a refusal part way says what was saved before it.
- Remove is a step under the opened project instead of the shell's confirm sheet: what
  goes and what stays, or every thing that refuses the remove now with a way to it, and
  `Remove from Moxi`. A removed project's row becomes one line with `Add it back`.
- With a module that knows where you worked, the folders worked in that no project holds
  show under the list, `Not a project` (or `Worked in this week` with no projects), one
  line each with `Add`, which opens the Add panel with the folder and its name filled.
- The README's page section describes the page as it now is.

## 0.1.4 (2026-11-08)

The first public release.

- projects needs moxi 0.1.6 or later.
- The `ui` extra needs moxi-ui 0.2.3 or later, which has the selected colour.
- The chosen project in the picker and the open project are edged with the theme's
  selected colour.
- The package metadata gains the README as its long description, keywords and
  classifiers.
- The README covers the commands, keys, kinds, the store and install.

## 0.1.3 (2026-11-07)

- New extra `notes`, for `moxi projects promote`.

## 0.1.2 (2026-11-07)

- The `ui` extra needs moxi-ui 0.2, where the page-server base now lives as
  `moxi_ui.loopback`.

## 0.1.1 (2026-11-07)

- The page's write routes ask ui's terminal check (interface 2) first and refuse with
  its line when they would write anywhere the user's terminal doesn't.
- projects needs moxi 0.1.4 or later.
