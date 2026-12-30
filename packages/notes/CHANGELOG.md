# Changelog

## Unreleased

- Notes doctor says to check whether Git runs when it cannot read the notes folder's
  registrations. Its exports warning names every kind of problem it finds.
- The doctor now explains every Notes problem in a plain sentence, with the remedy in
  words and a command you can copy when it can be run on its own. The Modules page
  shows Notes' short line and says which page its snapshot shows on, and the snapshot
  timer's entry names what it is for.
- An export row takes `max_file_mib`: a file larger than that many MiB is left out as
  `notes/over-limit`, with a line and in the marker's count. The new setting
  `export.max_file_mib` is the limit for every row that doesn't say; `0`, its default,
  sets none.
- An export of a folder with more paths than repo's committer takes in one commit now
  commits until nothing is left and only then pushes, so one `moxi notes export` gives
  the whole copy and a push never publishes a part of it under a marker that counts the
  whole.
- The start line's listener no longer imports the whole notes API before its first line,
  so a session's start loads the resolver and the settings alone and takes less time.
- The push gate reads whole files, commit messages and new names through repo's shared
  scanner.
- Notes asks before taking over an occupied notes folder on the first interactive
  install. If you decline or install unattended, the folder is left alone until you
  run `moxi notes setup` and agree. Updates honor disabled secret gates. The home-paths
  guard starts on for new installs, and the install list shows how to change it.
- Both gates keep the reason alone when a history line repeats a refused value or its
  fragment using a different Unicode spelling, such as separate accents or full-width letters.
- Both gates record the reason alone when the history line shares part of a refused
  value, even across differences in case or punctuation.
- Both gates clear history filenames with every set in use. A finding that spans the
  whole file can name the rule, a multi-file push can show the first finding's line,
  and an incomplete scan is recorded as `unreadable`.
- Both gates name a declared reason for each refusal, which repo's git hooks' history
  keeps; a secret in one file's content also keeps the file and the rule's name, and
  nothing kept holds a secret, a private name or a file's text.
- notes answers turns' start count (the `moxi.turns.start_previews` group) with its
  start line for a launch's folder and environment, built by the function its start
  row uses (`start_line`), before the launch and changing nothing. A folder not made
  yet gets the notes directory it will have.

## 0.1.3 (2026-12-24)

- The push gate asks the push address which branches and tags it has, and judges every
  commit it lacks, 200 at a time, saying how far it is on a long push. The question may ask
  you to sign in a second time. An address that doesn't answer within 90 s refuses the push,
  unless every ref pushed moves on from a tip this repo holds.
- Inside notes, `connector.pathrules.redaction_changes` and
  `connector.chathandoffs.heading_items`, which nothing used, are gone. What notes does
  is unchanged; `chathandoffs.heading_lists` still gives a handoff's lists.
- notes' guards file names, in `SETTING_KEYS` beside `GUARDS`, the settings the
  home-paths guard's verdict depends on: `guard.home_paths` and `prefix`.
- The snapshot spec says what runs it, for repo's Git hooks page: `commits and pushes
  your notes on its own` (or `commits your notes on its own` with no push remote; none
  while neither a session's end nor the timer starts a snapshot), and the timer
  `notes/snapshot` while `snapshot.timer` is on. notes answers for the spec in repo's
  `moxi.repo.specs` group (repo's interface 4), so the page reads both from notes' live
  config, and switching the triggers off clears the words at the next read.
- Landing. Branches a cloud session pushed to an export's repo (`notes-cloud/<id>`) land
  into the row's notes folder on the snapshot cycle, a row at most once every five
  minutes, with the new `export.auto_land` setting (true). A file changed here since the
  export is never overwritten: the session's copy goes beside it as
  `<stem>.cloud-<id>.<ext>`, a path landing won't write in place goes under
  `cloud-<id>/`, and a deletion of a file changed here is left; each is a waiting item.
  Unchanged means git would stage the export's blob for the file, and under `redact` that
  the redaction gives it back as it is. `moxi notes export land NAME [BRANCH] [--apply]
  [--json]` lands by hand, a dry run unless `--apply`; `moxi notes export waiting
  [NAME]... [--done PATH] [--json]` lists and clears the waiting items. The snapshot's
  prepare step leaves out landing's temporary files. A session path with an empty, `.`,
  `..` or `.git` part is left out (`notes/unsafe-path`), nothing is written outside the
  row's folder, and git checks each object landing fetches. A failed fetch leaves the
  doctor record `land.<name>`; the `exports` doctor row warns while items wait and when
  `export.auto_land` is on with the snapshot timer off.
- Filing a handoff no longer gives up its lock wait a few ms early on Windows under
  Python 3.13 and later.

## 0.1.2 (2026-12-18)

- Interface 3 adds `tree_at`, which writes a read-only copy of a notes folder as it stood
  just before a moment: from the last commit before it, with no later commit beneath it,
  for a folder in a git work tree, with the gap to that commit, else the files with every
  time before it, less the globs it is given to leave out, and lists each file the copy
  lacks with why. See "A notes folder as it stood at a moment".
- On Windows `tree_at` copies a file from a folder in no git work tree when it was changed
  some time after it was made, where it left every such file out as `changed`, and leaves
  out a file moved into the folder, renamed or given an older modification time after the
  moment, as it does on Linux and macOS. On every system a link, a pipe or another file
  put at a file's path while the folder is copied is left out, never followed or waited
  on, and so are the files of a folder swapped for a link or another folder.
  On Linux a file another program holds a lease on is waited for, up to 50 seconds, then
  named in the error.
- A new `sets` setting names the secrets sets that judge files and commit authors,
  as loadout's push does; it defaults to credentials and private-names. When it
  leaves out private-names, the push gate judges a push whose remote reads without
  credentials with private-names as well, without private-name allowances.
- The home-paths guard covers Pi's `write` and `edit`, main loop and each call a
  `codemode` script makes, which reaches it as its own call. It reads them as turns'
  `touched_files` does, and each path as Pi's tools read it, through the core's reader
  `moxi.paths.pi_path`: a leading `@` dropped, `~` in Pi's home, a `file://` URL made a
  path. A path the reader can't place is read as outside the notes root, with one debug
  line, and the call runs: the guard still never refuses.
- On Windows two `handoff` calls at once no longer refuse one of them as `write-failed`
  with "the chat-handoffs folder is outside the notes folder". While one call made the
  identifier's folder, the other could read it back in the `\\?\` long form, which failed
  a plain test that its spelling began with the notes root's. The folder now lies under
  the root when it, or a folder above it, is the root by identity, as the read tools
  decide it, so a long form, case or a short name never moves it outside; a folder that
  leads outside through a link is still refused. The call log names which check refused
  and the two spellings it compared.
- On Windows `moxi notes home-paths` finds a link whose target is under the home folder
  again (rule L): it read the target in the `\\?\` long form Windows reads a link back
  with, so no link matched and each was left as it was with no word. A link's target is
  now read through `moxi.paths.link_target` and matched with the system's separator, and
  the relative link written in its place is spelled with `\` there.
- On Windows `moxi notes home-paths --apply` writes the relative link. It renamed the new
  link onto the old one, which Windows refuses where the name is taken, so each link was
  left as it was and listed as "changed while this run read them". It now replaces it
  through the core's `moxi.files.replace`, which needs `moxi>=0.1.11`.
- `moxi notes home-paths` takes a session path under the home folder on Windows. Rule SI's
  root had to start with `~` or `/`, so a session path spelled from a home with a drive
  (`C:\Users\...`) was left whole and only Rule HP wrote its home as `~`, which a second
  run then took. The root may now start with the home folder itself, and on Windows `\`
  divides a session path as `/` does.

- On Windows, `list_notes`, `read_note` and `search_notes` give a note changed near the
  epoch its `modified` time where no zone is set to show times in: Windows refuses that
  local time in a zone west of UTC, and the zone's offset now stands in.
- `read_note` and `search_notes` read files on Windows. Their open asked for
  `O_NOFOLLOW`, which Windows lacks, so every read failed there; it now takes each open
  flag where the system has one, and the file read must still be the file judged. The
  search's walk read each file's link count from its folder entry, which on Windows is
  always zero, so it found nothing there; it now reads it from the file.
- notes' tools in the chat apps judge paths with the connector's file kit, provider
  interface 5, which the `connector` extra's connector 0.1.2 brings. On Linux and macOS
  nothing a chat sees changes. On Windows `list_notes`, `read_note` and `search_notes`
  now refuse a path Windows reads as another file or a stream (`note.md.`,
  `note.md:hidden`, a device name such as `NUL.txt`), and `search_notes` no longer walks
  into a junction.
- The pre-commit gate, the push gate and setup's preview (and so `moxi notes scan`) read
  what a commit or push adds through repo's shared reader, `moxi_repo.api.read_added`
  (repo interface 3), in place of reads of their own. They judge what they judged before,
  with the same allowances and lines. Two reads change. Every read of a commit, a tree or
  a blob, the export's copy included, skips replacement refs, so a local `git replace`
  stand-in is never judged in place of the object a push sends. And an author or
  committer is judged without the signature check `git log` prints above it when
  `log.showSignature` is on, which before could be judged as part of the identity. notes
  needs moxi-repo 0.1.3 or later.
- The push gate also judges each pushed commit's message and the name of each file a
  commit adds, with the credentials set only. A hit refuses the push as `message line <n>
  of <commit>` or `path <n> of <commit>` and never prints the text; a file whose name
  holds a credential is named by that number in its own lines too, and the `fix:` line
  names `@message` and `@path` as the paths an allowance takes. A private name in a
  message or a file name is still not judged, and the commit gate, the snapshot, the
  export, setup's preview and `moxi notes scan` judge what they judged before.
- Per-project exports. A row of the new `exports` table (`moxi config set notes
  exports.NAME '{ folder = "...", clone = "..." }'`) names a notes folder and a clone of
  a private repo. `moxi notes export [NAME ...] [--all] [--no-push] [--json]` copies the
  folder as the notes repo's `HEAD` holds it into the clone, less other projects' and
  rows' folders, `exclude` globs, links, submodules, files over `max_mib`, binary files
  unless taken, names this system can't hold and every file notes' judge finds a secret
  in now, judged at its notes-repo path against the notes repo's allowlists. It writes the
  marker `moxi-notes-export.json` with a judged catalogue of the listed rows, then commits
  and pushes through repo's committer with the spec `notes/export.<name>`, whose prepare
  step judges each staged file again. A per-row cache of path and blob ids judged clean,
  under a fingerprint of the judge's inputs, keeps later passes fast; it also keeps the
  ids of blobs found binary. A pass that takes out a file the export held prints a
  `history:` line. `moxi notes export list [--json]` prints every row.
- Three settings: `export.include_binaries` (false), `export.after_snapshot` (true) and
  `export.inline_files` (500).
- After a snapshot pass that committed, the timer, `moxi notes snapshot` and an ended
  session's pass export each row whose export the commit touched, one after another. The
  timer and the verb print the exports' lines; the snapshot's result and exit code stand.
  An export there that ends refused or failed before repo's committer ran leaves the
  doctor record `export.<name>`, cleared by the row's next export that succeeds.
- Interface 2: `exports()`, `export_for(root)`, `export(names, *, own_root, push,
  inline)`, `catalogue()`, `MARKER` and `FORMAT`. notes declares interfaces 1 and 2. A row
  that is a checkout's own export records the GitHub `owner/name` of the code repo it
  serves.
- A doctor row, `exports`: `fail` for a row that breaks a rule or whose clone is off
  `origin`'s default branch, `warn` while a row's remote holds files an export took out,
  `off` with no rows.
- notes needs moxi-secrets 0.1.1 or later: the judge's fingerprint reads secrets'
  `names_fingerprint()`.

- Shown times follow the core's time settings (`time.zone`, `time.clock`) through
  `moxi.times`: `moxi notes inbox list` shows when each one-off changed (`--json` keeps
  the UTC stamp), and `handoff`'s refusal after a full hour names when the next can be
  filed, with its weekday and date when that is the next day, in place of a UTC time.
  notes requires `moxi>=0.1.12`.
- The doctor's `topics` row, `off` while projects is not installed, now says so in a
  field of its own: `moxi doctor --json` writes `"needs": "projects"` on it. Its words
  are unchanged. notes needs moxi 0.1.10 or later.

- `handoff` now requires the shared Moxi identifier and files under
  `chat-handoffs/by-identifier/id-<identifier>/` with a matching header. Newest
  selection, duplicate detection and the hourly cap are independent for each identifier.
- notes provides `last-handoff` as an interface-4 keyed section. Startup reads only the
  exact identifier's checked handoff and never falls back to another identifier, project,
  agent, seat handoff, global newest file or legacy flat file.
- `moxi notes handoffs migrate --identifier IDENTIFIER PATH...` previews explicit,
  non-destructive legacy assignment; `--all` selects every checked legacy flat handoff
  and `--apply` copies them. Sources remain, collisions are preserved and retries are
  idempotent.
- The package metadata names Linux, macOS and Windows as the systems CI covers.
- Connector tool values now add `skip`, `next_skip`, `entries_total`, `modified_shown`,
  `source` and `unscanned`. Raw `modified` times use ISO 8601 with the shown zone's
  offset, while `modified_shown` follows the configured zone and clock. Every tool's
  text is rendered from its structured value.
- `handoff` in assistant apps files a handoff of a chat into the selected identifier's
  folder under `chat-handoffs/by-identifier/` when the user asks for one. Its description
  tells the app to call
  it only when the user asks, in the chat or in the user's own instructions to the app,
  and never on its own. Each handoff restates the whole conversation so far (what was
  decided, done and left open, and the follow-ups, as short items: lists of 30, the input
  at most 12,000 characters), redacted before it is written. `request`, the user's words
  or their first 300 characters, is optional and goes in the header, outside the digest.
  A call whose state matches that identifier's newest handoff of the last hour files
  nothing and isn't counted, so a retry files once. One cap per identifier is a backstop
  against a chat calling it in a loop: 90 handoffs in an hour, whatever their title, and
  the refusal says
  when the next can be filed. Every handoff's path is at most 180 characters and one the
  redaction leaves as it is, the slug cut or left out to fit; a prefix that leaves no room
  refuses `long-path`. A taken name is never overwritten, and nothing is put in place past
  15 seconds. The header's `type` comes from a new setting, `handoff.type`, empty by
  default.
- The resolver reserves `chat-handoffs` beside `topics` and `inbox`: no session's computed
  notes folder lands there.
- The README's "In the Claude apps" says how these chat handoffs relate to the seat
  handoffs agent sessions keep in each notes directory's `handoffs/` folder.
- notes gives the connector's `startup` tool its keyed `last-handoff` section, `Last
  handoff`: the exact identifier's newest handoff of the last 7 days, with when it was
  filed and its
  title, a count of the items not shown, its path alone on a line, and up to four open
  items and follow-ups. It shows only a file whose digest proves it is `handoff`'s own and
  whose path line shows whole and unchanged, else the next older one. The provider loads
  the connector's interface 2, and without it serves its tools and no section; the
  `connector` extra now needs connector 0.1.1.
- `search_notes` cuts and folds words as memory's index does, through SQLite's
  `unicode61` tokenizer with `remove_diacritics 2` and no stemmer, so `cafe` finds
  `café`, as search_memory does. A path and a text are folded the same way. Where
  SQLite has no FTS5, a character is folded by its decomposition without its accents.
  whose path line shows whole and unchanged, else the next older one. The provider
  requires the connector's interface 4; an older connector cannot load its tools or
  section. The `connector` extra now needs connector 0.1.2.
- With the secrets release whose credentials set finds `sk-` keys and real URL
  passwords, every judge (the snapshot, the pre-commit and push gates, the clean filter)
  refuses a note holding one. A note already committed with one is refused when it is
  next committed with a change.
- notes' tools in the Claude apps need the secrets release with `chat_redact` and the
  connector release with `Limit`. Neither is released yet; notes' floors on them rise
  when they are.
- `search_notes` in the Claude apps finds notes by words in their path or text: whole
  words, case ignored, every word needed, path hits first and then the newest, at most
  20. Its walk never follows a link and opens only files `read_note` would read, at most
  1 MiB each, and stops at 6 seconds; each match is read again, put through the chat
  redaction and kept only when every word still matches, until 16 seconds after the call
  began. A word that sits only inside a redacted secret finds nothing.
- Two tools in the Claude apps, with the `connector` extra: `list_notes` lists one folder
  of the notes root (folders by name, then files newest first, 200 a page, and a count of
  what it hides), and `read_note` reads a text file a page at a time (400 lines and 40,000
  characters, a line cut at 4,000). A note is read whole, at most 2 MiB, and put through
  secrets' chat redaction whole before it is split or cut; line numbers count the
  redacted text. Each tool refuses `redaction-off` when a chat set can't run, never
  returns a text secrets couldn't scan, runs at most two calls at once, and ends a call
  at 20 seconds.
- A `connector` extra and a provider for the connector, the public MCP host, so notes can
  give tools to the Claude apps. The `connector` extra brings the host and python-stdnum,
  which secrets' personal-data set runs with, so the tools redact with every chat set
  from `connector` alone; a `secrets` extra names that set and adds nothing more. The
  install line is `moxi-notes[connector,secrets]`. The provider reads only the notes root,
  judges every path by one
  set of rules (relative, no dot part, no secret path, no name the chat redaction would
  change, links followed and judged again, plain files of one link, text only, a size
  cap, and the file read checked against the file judged), and shows a `root` and a
  `redaction` status row.
- Under `action = redact`, the committed copy redacts a secret beside a `gitleaks:allow`
  mark or on a line a rule's line allowlist names, which the gates still pass, and a
  token an invisible character splits, which the gates now refuse too; only an allowlist
  line keeps a value whole. A note that is one split secret with no line end is left
  out. notes' code is unchanged: it follows secrets' `redact` and `scan`.
- `moxi notes home-paths [--apply] [--json] [--limit N]`: across the notes folder's files,
  each path under your home folder becomes `~` and each Claude Code session path becomes
  its session id, and links into the notes folder become relative. A dry run unless
  `--apply`, which changes only committed files and commits nothing. A home path right
  after a quote or a non-assignment `=` outside JSON stays as written. Its `--json`
  shape is new and stable.
- The home-paths guard, `notes.home-paths`, registered with turns: an agent's file write
  under the notes root that spells your home folder or your login reads one line after
  it saying how to write it instead. It tells and never refuses. Its switch is the new
  setting `guard.home_paths`, off by default; setup asks about it with yes as the
  default, and says that with it off nothing warns.
- Setup's preview, when files it found spell your home folder, names `moxi notes
  home-paths` above the allowance lines, and the README says the same before them.
- The `prefix` setting's text, its two errors and the README's settings table no longer
  suggest your user name: the example is `work`, and the setting's text says notes are
  often pushed and shared, so pick a plain word, not your login.
- Every setting carries page fields, which `moxi config notes show --json` prints
  and the settings page draws: a plain label, a line where the label can't carry it,
  a unit on the largest file and the snapshot interval, and words for each way a
  commit handles a secret. notes needs moxi 0.1.9 or later.
- A notes repo whose git dir isn't a folder named `.git` (made with
  `git init --separate-git-dir`, or backed by a bare `notes.git`) still has no private
  allowlist, but while no private file is there its judges apply the public
  `.secrets-allow` and the doctor's `allowlist` row passes. A private file put there is
  refused as before: no allowance applies and the row fails.

## 0.1.1 (2026-11-08)

- Config keys `max_mb`, `snapshot.interval` and `snapshot.auto` are now `max_mib`,
  `snapshot.interval_minutes` and `snapshot.session_end`. An old key, set in the config
  file, is refused, naming the new one.
- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi_notes.api.Resolution`: the keyword `dir` is now
  `notes_dir` (the attribute is still `dir`).

The first public release.

- `moxi notes dir` says why a folder has no notes directory: an excluded folder, a
  computed folder inside the topics or inbox folder, or a folder outside your home.
- The package metadata gains the README as its long description, keywords and
  classifiers.
- The README installs from PyPI and says Linux is supported and macOS and Windows
  untested. The README's links work on PyPI.
- `moxi doctor notes` no longer fails a missing notes root before notes' setup has run
  in this home. It warns that setup hasn't run and names `moxi install notes`. A root
  that goes missing after setup still fails.
- notes needs moxi 0.1.6 or later.
