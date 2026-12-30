# moxi-notes

Moxi's notes module gives every agent session a notes directory, snapshots your notes
folder into git, and keeps secrets out of what it commits.

1. **It finds a session's notes directory.** From your notes root, a project's own notes
   folder (with the projects module), or the session's path: `~/code/alpha` gets
   `~/notes/code/alpha`, whichever subfolder, linked worktree or symlinked spelling of the
   project the session starts in. A session in your home folder itself, outside it, or in
   an excluded folder gets none.
2. **It says it at session start.** One line, `Notes directory: <path>`, through a turns
   start listener, at every start (a new session, a resume, a clear, a compact). Each
   project's `handoffs/` folder lives in its notes directory. turns' start count reads the
   same line before a launch, from the launch's folder (one not made yet gets the notes
   directory it will have) and its environment, and changes nothing.
3. **It snapshots the notes repo after setup.** When an agent turn or session ends, a
   background pass of repo's committer commits the notes folder, so no turn waits for git.
   An optional timer covers edits made outside sessions.
4. **It keeps secrets out of the history.** A pre-commit gate and a pre-push gate, both
   registered with repo, judge every file a commit or a push would carry against the
   secrets sets named by notes' `sets` setting (`credentials` and `private-names` by
   default). A file with a secret is left out of the commit, or committed redacted, as
   you choose with `moxi notes setup`. A push that would carry one is refused.
5. **It checks the notes' frontmatter** against document types you declare, without
   writing anything, and can add the keys it can infer when you ask it to.
6. **It exports one project's notes** to a private repo of that project's own, judged
   again for secrets, so a cloud session for the project can clone its notes and no
   one else's (see "Exports").

```sh
moxi install notes
moxi notes dir                 # this folder's notes directory
moxi notes snapshot            # commit a snapshot now
moxi doctor notes
```

## Commands

| Command | Does |
|---|---|
| `moxi notes dir [PATH] [--json]` | print the notes directory for PATH (default: here); when it has none, say why and exit 1 |
| `moxi notes handoffs dir [PATH]` | print that notes directory's `handoffs/` folder |
| `moxi notes handoffs migrate --identifier IDENTIFIER PATH... [--apply]` | preview or apply non-destructive copies of checked legacy chat handoffs under one identifier; use `--all` instead of paths for every checked legacy file |
| `moxi notes snapshot` | run one snapshot pass now and print repo's line; after a commit, also export each row the commit touched and print their lines; then land what cloud sessions pushed (see "Notes written in a cloud session") |
| `moxi notes scan [--json]` | what a snapshot would leave out now, with rules and lines; changes nothing; exit 1 when any file would be left out |
| `moxi notes inbox list [--json]`, `add SLUG`, `rename SLUG NEW` | inbox one-offs: folders of notes for work with no project |
| `moxi notes setup` | ask setup's questions again and write what they change |
| `moxi notes validate [--json] [--unfiled] [--limit N]` | check every note's frontmatter against the types file; writes nothing; exit 1 only when the types file can't be used or the root is not a folder |
| `moxi notes backfill [--apply] [--json] [--limit N]` | the required keys each filed note lacks and that can be inferred; a dry run unless `--apply` |
| `moxi notes home-paths [--apply] [--json] [--limit N]` | write each path under your home folder as `~` and each session path as its session id; a dry run unless `--apply` |
| `moxi notes export [NAME ...] [--all] [--no-push] [--json]` | export each named row, every row with `--all`, or with neither the row whose folder is this folder's notes directory; exit 0 when each exported or was clean, 3 when one was refused, 1 when one failed |
| `moxi notes export list [--json]` | every export row: name, folder, clone, remote, last export, listed, the code repo it serves, and a row's problem |
| `moxi notes export land NAME [BRANCH] [--apply] [--json]` | land the branches cloud sessions pushed to row NAME's repo, every `notes-cloud/` branch not yet landed or only BRANCH; a dry run unless `--apply`; exit 0 when every file was written or listed as waiting, 3 when refused, 1 when it failed |
| `moxi notes export waiting [NAME]... [--done PATH] [--json]` | what landing wrote or left for you to look at, per row; `--done PATH` clears one item |

`MOXI_NOTES_DIR`, set by the launcher for one launch, overrides the computed folder for
that session and for `moxi notes` run in it. Exit codes: 0 done, 1 an error, no notes
directory, a scan that finds a file a snapshot would leave out, a types file validate or
backfill can't use, a backfill write that failed, or a home-paths run that left a file
alone, 2 bad arguments or a bad setting, 3 refused.

`moxi notes scan` judges the notes folder's files the way the setup preview does, which
is the way a snapshot does. Under `leave-out` it lists every file with a finding. Under
`redact` it asks the clean filter about each one: a file the filter redacts is listed as
committed with its hits blanked, and one it can't redact is listed as left out. A
symbolic link whose target holds a finding is listed as left out too, since git runs no
clean filter on a link. A file
already committed stays as committed until it changes. `--json` prints one object, the
same shape whatever the exit code, and other tools read it, so the shape stays stable:

```text
{"root": str, "action": "leave-out" | "redact", "judged": int,
 "left_out": [{"path": str, "reason": str,
               "findings": [{"rule": str, "line": int | null, "note": str}]}],
 "redacted": [{"path": str, "findings": [...]}],
 "authors": int, "allowlist_problem": str | null, "error": str | null}
```

Lists are sorted by path. `rule` is `<set>/<rule id>`. `line` is 1-based, or null for a
whole-file finding such as `notes/too-large`. No finding carries the text that matched.
`authors` counts the commit identities the push gate would refuse for a private name.
`error` says why nothing could be judged, and the lists are then empty.

## What setup costs, and what it asks

`moxi install notes` brings turns, repo and secrets with it. The notes folder defaults to
`~/notes`. Setup prepares a missing or empty folder automatically. On the first install,
if the folder already holds something and you're at the keyboard, Moxi asks to look after it.
Even an empty Git repo counts because it holds `.git`. Enter accepts and lets setup make a
Git repo if needed, register the secret checks and set up snapshots.

If you decline or nobody is at the keyboard, notes leaves the existing folder alone.
Updates, turn and session endings, and the snapshot timer leave it alone too. Run
`moxi notes setup` at a terminal when you want it looked after. If setup already looks after your
folder, updates keep using it and honor any secret gate you've disabled.

The install list shows what is on, what is off and how to change it. On a new install,
the home-paths guard is on, the snapshot timer is off, and snapshots push only if you
configure a push remote. Use a private repo you can push to with an SSH key or a
credential helper.

Run `moxi notes setup` at a terminal to choose the settings yourself. It asks about
looking after an occupied folder first, then offers these choices:

1. **Where are your notes?** Default `~/notes`. When that folder is in no git repo, setup
   offers to make it one (`git init`, default yes); with no terminal it takes the yes, so a
   run from a script makes the folder and its repo. That is the only `git init` notes ever
   runs: nothing in notes makes a git repository inside your notes folder, because the
   committer leaves a nested repository out of every snapshot. A notes folder that sits
   inside another repo, below its top, gets no snapshots or gates; make it a repo of its
   own.
2. **What a commit does with a secret.** Leave the file out until you fix it (the default),
   or redact it: the committed copy gets `[REDACTED:<rule>]` and the file on disk keeps the
   text. Read the warning below before you choose redact.
3. **Where snapshots are pushed**, when the repo has remotes and no push remote is set.
   Enter or `none` means no push.
4. **The home-paths guard** (below): whether an agent is told when a note it writes
   spells your home folder or your login. Enter keeps your saved setting, or turns the
   guard on if you have no saved setting.

Setup previews what snapshots would hold back (below), registers both gates and saves
the snapshot spec. Running `moxi notes setup` at a terminal also re-enables disabled gates.

Changing `root` or `action` later by hand takes `moxi notes setup` to take effect; until
then `moxi doctor notes` shows the mismatch.

### The preview, and your private names

The preview judges every tracked and untracked file of the notes folder (ignored files and
nested repos aside) as a snapshot would, and prints how many hold a secret, the first ten
with their rules and lines, and how many commit authors the push gate would refuse.

Your private names list (in secrets' config) usually holds your own login and user name. A
note that spells a path under your home spells your login, so the list hits every such
note: on one real notes tree that was 3,250 of 6,869 tracked files. Until you allow it:

- with leave-out, each such file leaves the snapshots at its next change;
- with redact, the committed and pushed copy has those paths blanked, and a cloud session
  that reads the pushed copy sees them blanked;
- a commit you make by hand under that name is refused at push, because the push gate
  scans each commit's author and committer for private names.

Most of those hits are paths, and two kinds of path need not spell your login at all: a
path under your home written out in full, and a Claude Code session path, whose folder
name is built from your home folder. Run `moxi notes home-paths` and read what it would
change, then run it with `--apply` and commit (Home paths, below): the paths become `~/...`
and session ids, and the hits they made go away. When files the preview found spell your
home folder, it prints a line that says so above the allowance lines.

So the preview ends with the allowance lines that would keep what it found, and the full
path of the private allowlist they go in, `<common git dir>/secrets-allow-private` (for a
plain repo, `~/notes/.git/secrets-allow-private`):

```text
*	private-names/private-name	text:<the word>	<today>	paths in my own notes
@author	private-names/private-name	text:<the word>	<today>	my own commits
```

Add the ones you mean to keep, as they are (the fields are tab-separated). The next
snapshot takes the files they keep.

## Snapshots

Each snapshot is one pass of repo's committer with notes' spec, `notes/snapshot`: the whole
notes root, at most one commit per `snapshot.interval_minutes` minutes, authored `moxi notes` with
the email `notes+<device>@moxi.invalid` (one author per machine, so a snapshot fetched from
another machine never throttles this one), and pushed to `snapshot.push` when set.
The spec is rebuilt from notes' config at every pass notes starts, so a config edit takes
effect at the next pass; `moxi repo commit` runs it as last saved.

- An ended turn starts a pass at most once a minute; an ended session always starts one.
  Neither waits for it.
- A session's last edits are committed within `snapshot.interval_minutes` + 6 minutes after it
  ends (21 minutes with the defaults), while the machine stays up and `snapshot.session_end` is
  on, even when no other event comes. A failed push of that commit is tried once more
  after the push backoff. If the notes repo's lock is held for five minutes, the wait ends
  and `moxi doctor` shows a `settle` record.
- The timer (`snapshot.timer`, off by default) runs the same pass every 15 minutes outside
  sessions, through systemd, launchd or the Task Scheduler.
- A pass never pulls. A push the remote rejects (another machine pushed first) stays a
  push record in `moxi doctor repo` until you pull.
- After a pass that committed, the same process exports each row whose export the
  commit touched, one after another (`export.after_snapshot`, on by default; see
  "Exports"). An export never changes the snapshot's result.

Repo's doctor rows report the last snapshot against its interval, commits not pushed and
paths left out for over an hour.

Notes also says what runs the spec, for repo's Git hooks page: one line, `commits and pushes
your notes on its own` (`commits your notes on its own` with no `snapshot.push`), and,
while `snapshot.timer` is on, the timer `notes/snapshot`, which the page links to on the
Services page when services is installed. With `snapshot.session_end` and the timer both
off, only `moxi notes snapshot` takes a snapshot, and the page says nothing. notes answers
for its spec in repo's `moxi.repo.specs` group, so the page reads these words from notes'
current config, even before another pass re-saves the spec.

## Secrets

### What is judged

Every judge reads whole files from git's object store, never a diff, and scans each with
the sets named by notes' `sets` setting at its path. The default is `credentials` and
`private-names`. The snapshot's prepare step, the pre-commit gate, the clean filter and
setup's preview use those configured sets. The push gate uses them for files and commit
identities; commit messages and the names of new files take `credentials` only.

When the setting leaves out `private-names`, the push gate asks whether the push URL can
be read anonymously over HTTPS. If it can, files and identities are also checked for
private names, without private-name allowances. A refusal or not-found answer leaves the
setting standing. So does an unknown answer: an SSH-only or offline host, a host that
blocks anonymous HTTPS, and a local path are not treated as public.

A file larger than `max_mib` is a finding of its own: raise `max_mib` to have it judged.
Two allowlist files keep hits you have judged, each read where secrets accepts it:

- `.secrets-allow` at the top of the notes folder: credentials lines only, and it may be
  committed;
- `secrets-allow-private` in the notes repo's common git dir, where git never tracks it:
  lines of any set, `@author`, `@message` and `@path` lines and `text:` matches for
  private names.

A `.secrets-allow-private` at the top of the folder is never read (and a snapshot would
commit it); the doctor warns about one.

An allowlist with a malformed line reads as empty, which only takes allowances away: every
file with a hit is left out and every push with one is refused until you fix the line, and
the doctor names the file and the line.

**A notes repo whose git dir isn't a folder named `.git` has no private allowlist.**
secrets reads the private file only from inside a `.git` folder or its own config folder,
so a notes repo made with `git init --separate-git-dir`, or one whose common git dir is a
bare `notes.git`, can't keep one. That fails closed: no private allowance applies, and
every file with a private name stays left out and every push with one is refused. While
no private file is there, the public `.secrets-allow` still applies. A private file put
there is refused: every judge then reads no allowances at all, and the doctor's
`allowlist` row fails. Keep the notes repo's git dir at `<notes>/.git`.

### What a hit does

| commit | `action = leave-out` | `action = redact` |
|---|---|---|
| a snapshot | the file is left out and the rest commits; the pass's record names it | the clean filter committed it redacted; a file it couldn't redact is left out |
| a commit by hand | the file is left out and the rest commits, with one line naming it | refused, naming the fixes: `git add` the file again so the filter redacts it, remove it, or add an allowance |
| a commit by hand that concludes a merge, a cherry-pick, a revert or a rebase step | refused, with the fixes and the index unchanged | the same |
| a push | refused | refused |

On a hand commit that concludes a merge or a rebase step, leaving a file out would drop the
change the commit brings in, so the gate refuses instead. A rebase step is judged only when
you conclude it with `git commit`. `git rebase --continue` makes its commit without running
the pre-commit git hook at all, both after a conflict you resolved and at an `edit` stop
with changes staged, so a secret in that step reaches your local history; the push gate
refuses it at push. Conclude such a step with `git commit` to have it judged then.

The push gate is the backstop: it judges every commit the remote lacks, as each push
address lists them, each new file and
each author and committer line, and refuses the push on any hit not kept by an allowlist.
It also judges each pushed commit's message and the name of each file a commit adds, for
credentials only: a private name there is not judged, since notes is your private repo.
Neither text prints. A hit reads `message line <n> of <commit>` or `path <n> of <commit>`,
the file's place among that commit's new files, and a file whose name holds a credential
is named that way in its own lines too. An allowance for one takes the path `@message` or
`@path` in either allowlist, matched by `sha256:` or `*` as for a file. A snapshot never
judges a file's name, so a credential in one is caught here, and the commit that added it
has to be rewritten before the push goes.
It reads what a push carries through repo's shared reader (`moxi_repo.api.read_added`)
and judges the objects git sends:
a replacement ref (`git replace`) never stands in for a commit or a blob, and an author
or committer is judged as `git log` prints it, with no signature check in it when
`log.showSignature` is on.
Asking the push address what it has may ask you to sign in a second time (a passphrase, a
touch key, a name and password), up to four times when it doesn't answer, with at most
90 s in all. A long push is judged 200 commits at a time and says how far it is; if you
end it while it checks, nothing has been sent. An address that doesn't answer refuses the
push, unless every ref pushed moves on from a tip this repo holds.

A refusal of either gate goes in repo's git hooks' history with its reason key (`secret`,
`unreadable`, `config` and the like). For a content finding with a filename cleared by
every set in use, plus credentials and private names, the history can keep a line such as
`plan.md adds a credentials/github-pat`. When there are several findings, the line counts
the rest. The record also names the file when only one file had findings. It leaves out
both details if the line shares four consecutive letters or digits with any refused value,
or contains a whole shorter value. The comparison ignores case and characters other than
letters and digits. The history never keeps a secret, a private name, a message's words or
a line of a file.

### Redaction, and what it costs you

With `action = redact`, a git clean filter puts the redacted text in the index at
`git add`; the file on disk keeps the original. A file it can't redact (binary, over
`max_mib`, one whose redaction would leave nothing but a placeholder, or one the filter
fails on) is staged as it is, then left out by the snapshot and refused at push. The
filter is not required, so its failure costs only the files it failed on, never another git
command. The attribute that runs it lives in the git dir's `info/attributes`, never in a
tracked `.gitattributes`.

**What git writes back is the redacted copy.** Checking out another commit, `reset --hard`,
`stash` and its `pop`, a merge, a rebase, and a pull that changes the file all write the
committed text over your file, and the original is lost. Another machine that clones the
notes repo gets the redacted text.

**A mark keeps nothing in the committed copy.** The filter redacts a secret beside a
`gitleaks:allow` mark, or on a line one of a rule's line allowlists names (a secret
mount, a JavaScript import), though the gates let such a line through. It also finds a
token an invisible character (a zero-width space, a soft hyphen) splits, as the gates do,
and a note that is one secret with no line end, split or not, is left out. The placeholder is
what git writes back over your note. To keep a value whole, give it a line in one of the
allowlist files under "What is judged".

**A clone without the filter commits unredacted text.** git ignores an attribute whose
driver isn't configured, so a second clone of the notes repo, set up by hand, commits
secrets as they are. notes guards only the clone at its configured root: the doctor fails
there when `action = redact` and the driver or the attribute is missing. A clone notes was
never told about has no gates at all, so its commits and pushes are not judged.

## Validation

`moxi notes validate` reads every `.md` file under the notes root and reports what its
frontmatter (the `---` block at the top) says against the document types you declare. It
writes nothing, and everything it finds is information: it exits 0 whatever it finds. It
exits 1 only when the types file can't be used, with the file, the line and the reason,
or when the root is not a folder.

You write the types file; notes never does. It is TOML at `doc-types.toml` under the root
(the `types` setting):

```toml
required = ["type", "project", "description", "tags", "updated"]   # the default

[[type]]
name = "design"
homes = ["*/designs/*/design.md"]   # globs under the notes root: * stays in one folder, ** crosses
nature = "record"                   # record, living-state or ephemeral
priority = 50                       # optional; the highest matching type wins a file
status = ["open", "closed"]         # optional: the values a status: key may take
frozen = false                      # optional: a corpus nothing writes any more
exempt = false                      # optional: another tool's format, never opened
```

Each file is `filed` (a type's homes win it, and its frontmatter is checked), `frozen`,
`exempt` (both counted, never opened) or `unfiled` (no home matches; counted by top
folder, never opened). With no types file every file is unfiled, and each one's
frontmatter is still checked against the default required keys. The findings are
`missing-frontmatter`, `unreadable-frontmatter`, `missing-required`, `unknown-type`,
`type-disagrees-with-home`, `unknown-keys`, `unknown-status` and `ambiguous-home` (two
types claim the file at the same priority). The walk never descends into `.git` or a
vendored folder (`node_modules`, `.venv`, `venv`, `site-packages`, `vendor`,
`bower_components`) and never follows a symlink; it counts each one it skipped.

`moxi notes backfill` proposes, for each filed note, the required keys it lacks and that
can be inferred: `type` from its home, `project` (with the projects module) from the
project whose notes folder holds it, and `updated` from its modified date. It never
infers `description`, `tags` or any other key a person writes, never replaces a key that
is there, and gives no proposal for a note whose frontmatter it can't read or whose home
is a tie. It writes only with `--apply`, only regular files under the root, and never
through a symlink; a second run adds nothing. The next snapshot commits what it wrote.

## Home paths

A note that spells a path under your home folder (`/home/you/x`) spells your login, and
so does a Claude Code session path, whose folder name is built from it
(`~/.claude/projects/-home-you-x/<id>.jsonl`). `moxi notes home-paths` rewrites both
across the notes folder's files (tracked and untracked, ignored files and nested repos
aside). It takes your home folder from the OS, so it needs no setup beyond notes' `root`.

- A session path becomes the part of it that starts at its session id:
  `~/.claude/projects/-home-you-x/<id>.jsonl` becomes `<id>`, and
  `/tmp/claude-1000/-home-you-x/<id>/scratchpad/probe.py` becomes
  `<id>/scratchpad/probe.py`. `moxi sessions find <id>` still finds the session.
- A path under your home folder, where a word starts, becomes `~`: `/home/you/x` becomes
  `~/x`. A URL (`file:///home/you/x`), a longer path (`/var/home/you`), another user's
  home (`/home/you2`) and another case stay.
- Outside `.json` and `.jsonl` files, a home path right after `"`, `'`, or a `=` that is not
  a shell assignment's (`--opt=`, `key = "...`) stays as written, since no shell or config
  reader expands `~` there. Such a file is listed `quoted`.
- A symbolic link whose target is under your home folder and inside the notes folder
  becomes a relative link to the same target.
- Every byte outside a change stays as it was: encoding, line endings, a missing final
  newline. A binary file (a NUL byte in its first 8 KiB) and one over `max_mib` are
  listed, not read.

Run it with no flag first. It writes nothing and prints a summary (home paths, session
paths and the sessions they name, places left `quoted`), then each change as
`line: before -> after`, files sorted by a review class: `code` (a change in a fenced
block or a code span), `data` (`.json`, `.jsonl`, `.tsv`, `.csv`), `diff` (`.diff`,
`.patch`), `quote` (a change on a `>` line) and `prose`. Read the first four in full and
sample prose. Every class is rewritten by the same rules.

`--apply` writes only files git tracks that match the index and `HEAD`: while any file it
would change is untracked or modified, it refuses the whole run, changes nothing and
names them. A file that changes while it runs is left alone and named; commit or drop
that change, then run again. It commits nothing: its last line prints the commit,
`git -C <root> commit -am "notes: home paths written as ~, session paths as ids"`, so
the rewrite is one commit you can revert. A second run changes nothing.

What it leaves, each file listed under `left` with its reason: `binary`, `too-large`,
`link-outside` (a link whose target is outside the notes folder), `untracked` and
`modified` (an `--apply` refused), `read-only`, `changed`, `quoted`, and `login`, a file
that still spells your login after the pass (a bare mention, another case, a project
folder name with no session id after it). The text report counts the long lists;
`--json` prints every change and every file left, and other tools read it, so the shape
stays stable:

```text
{"root": str, "home": str,
 "files": [{"path": str, "class": str,
            "changes": [{"line": int, "kind": "home" | "session" | "link",
                         "before": str, "after": str}]}],
 "left": [{"path": str, "reason": str}],
 "counts": {"files": int, "changes": int, "by_class": {str: int}, "by_kind": {str: int},
            "sessions": int, "quoted_left": int},
 "error": str | null}
```

A change's `line` is 1-based, 0 for a link; `before` and `after` hold about 40
characters around it. `sessions` counts the distinct session ids kept; `quoted_left` the
places left `quoted`. `error` names a refused run.

### The home-paths guard

`notes.home-paths` is a guard turns runs before an agent's file write: Claude Code's
`Write` and `Edit`, Codex's `apply_patch`, OpenCode's `write` and `edit` (turns reaches
no OpenCode call before it runs yet) and Pi's `write` and `edit`, the main loop's and every
subagent's, and on Pi each call a `codemode` script makes. A Pi path is read as Pi's tools
read it (`moxi.paths.pi_path`); one that reader can't place counts as outside the notes
root, and the write goes ahead unremarked. When the file
is under the notes root and the text spells your home folder's path where `moxi notes
home-paths` would write `~`, or your login as a word (any case, no letter or digit beside
it), the write goes ahead and the agent reads one line after it:

```text
This note spells your home folder or your login. Write `~/` for a path under your home, cite a session by its id, not its transcript's path, and write `{user}` where `~` can't stand.
```

It tells and never refuses. It reads no allowlist, so an allowance that keeps your login
in the snapshots does not quiet it. A login shorter than three characters is not looked
for. When a real folder named like your login sits at the top of the notes root, or
`prefix` is your login, a pointer into that folder (`~/notes/<login>/x`, or `<login>/x`
where `x` is in that folder) doesn't count. A write it doesn't see, such as a shell
redirect, goes unremarked; `moxi notes home-paths` lists the file at its next dry run.

Its switch is `guard.home_paths`. New installs turn it on, and updates keep your setting.
Naming `notes.home-paths` on turns' `guards.run` runs it too.

## Exports

An export copies one project's notes folder into a private repo of its own, so a cloud
session for that project can clone that project's notes and nothing else. Each export is
a row of notes' `exports` table, set whole with `moxi config set`:

```sh
git clone <your new private repo> ~/exports/api-notes
moxi config set notes exports.api '{ folder = "work/api", clone = "~/exports/api-notes" }'
moxi notes export api
```

| row key | default | what |
|---|---|---|
| `folder` | `""` | the notes folder, relative to the notes root; empty means the notes folder of the project whose projects key is the row's name, read at each export |
| `clone` | required | a git clone of the export's private repo; notes writes its whole work tree |
| `url` | `""` | for an export on your own git server, the HTTPS URL a session clones it from; empty means the clone's `origin` when that is HTTPS; unused for GitHub |
| `include_binaries` | `export.include_binaries` | take binary files too |
| `max_file_mib` | `export.max_file_mib` | the largest file the export takes, in MiB; `0` sets no limit of the row's own |
| `exclude` | `[]` | globs under the folder to leave out, such as `designs/*/versions/**`: `**` is any run of folders, `*` and `?` stay within one name |
| `listed` | `true` | whether the row is in the catalogue every export carries |

A row is refused when its name is not a lowercase key (`[a-z0-9][a-z0-9_-]*`) or is
`list`, `land` or `waiting`; when its folder is empty and no projects key has its name; when the
folder is outside the notes root, or is or holds the notes root, the base (the root joined
with `prefix`), topics or the inbox, each of which holds many projects' notes; when the
clone is inside the notes root, is another row's clone, or is not a git work tree's top;
or when `url` is set and is not an `https://` URL. The folder is checked again at each
export, since a projects row's notes folder can change. The repo's name is never a
setting: notes reads it from the clone's `origin` each time.

### What an export holds

- **The folder as last committed.** An export reads the notes repo's `HEAD`, not the
  files on disk, so what it takes already passed a snapshot's judging. An edit made since
  the last snapshot is not in it yet. A folder outside the notes repo, or a notes root
  that is no git repo, has no snapshots, and its export is refused.
- **Less other projects' notes.** Every folder inside the exported one that is another
  project's notes folder (one projects names, or a topic's) or another row's folder is
  left out, even while that row has a problem. When projects is installed but can't be
  loaded or read, the export is refused rather than run without its folders. Without
  projects, notes can't tell a nested project's folder from a
  subfolder: give that project its own row, which takes it out of its parent's export.
- **Less what is left out, each with a line.** A file a glob in `exclude` names
  (`notes/excluded`), a symbolic link (`notes/symlink`, since it can name a file outside
  the folder), a submodule (`notes/submodule`), a file over `max_mib` (`notes/too-large`),
  a file over the row's own limit (`notes/over-limit`), a binary file unless the row takes them (`notes/binary`), a name this system can't hold
  (`notes/unwritable-name`: one Windows refuses, or one that differs from another only by
  case where the file system ignores case), and a file with a secret in it (its rule).
- **Binary files are left out by default.** A file with a NUL in its first 8,000 bytes is
  binary. `export.include_binaries` takes them for every row that doesn't say;
  `include_binaries` in a row decides for that row.
- **A row can cap a file's size.** `max_file_mib` in a row leaves out every file larger
  than that many MiB, so a large file added later stays out without a glob of its own.
  `export.max_file_mib` is the limit for every row that doesn't say, and `0`, its default,
  sets none: then `max_mib` alone decides. A file left out this way has a line and is in
  the marker's `left_out` count, like any other.

Every file is judged with notes' own judge, the `credentials` and `private-names` sets, at
the path it has in the notes repo and against the notes repo's two allowlists, so an
allowance you made there applies to the export too. A file with a finding is left out
and its path and rule printed, never its text. A file edited by hand in the clone is
judged before it is pushed, and a file put in the clone outside `notes/` is never pushed
(`notes/not-exported`).

### The judge's cache

To stay fast, notes keeps per row, in its state folder on this machine, each notes-repo
path and blob id it judged clean together, and a fingerprint of everything the judge
reads: notes' and secrets' versions, a digest of your private-names list (never the list
itself), `max_mib`, and a digest of each allowlist file. A file is judged again when its
path or content changes. Every file is judged again when the fingerprint changes, or when
one of its inputs can't be read. The cache also keeps the blob ids it found binary, with
no path and no text, so a pass with binaries off doesn't read every binary file again.
Nothing in it holds a note's text.

### The export repo

```text
moxi-notes-export.json     the marker
notes/<path>               each exported file, at its path inside the folder
```

The marker is part of notes' interface 2 and other tools read it, so its shape stays
stable; a change to it raises `format`:

```text
{"format": 1, "name": str, "made": str, "source": str,
 "files": int, "left_out": int, "include_binaries": bool,
 "catalogue": [{"name": str, "repo": str | null, "url": str | null,
                "project": str | null, "made": str | null}]}
```

`made` is the UTC time of the export that wrote it and `source` the notes commit it read.
`left_out` counts the files left out; their paths and rules are printed on your machine
and never pushed. The folder's path is not in it, since a path often names a client or a
person. The marker is written again only when the files, the counts or the catalogue
changed, so an export with nothing new commits nothing.

`catalogue` lists every row whose `listed` is true: its name; `repo`, its GitHub
`owner/name`, or null; `url`, the HTTPS URL a session clones it from when it is on your
own server, credentials taken out, or null; `project`, the GitHub `owner/name` of the code
repo it serves, or null; and when it last pushed, or null. Every session that gets any
export can read these for every listed row, never their notes. Set `listed = false` to
keep a row's name and repo out of every session not given it. Each catalogue value is
judged as the notes are, at the marker's path: a row with a finding is left out of the
catalogue and the line names the row and the field, and a finding in the marker's own
`name` refuses the export. A row with a problem is not listed.

notes records `project` only for the row that is a checkout's own export: the row whose
name is a projects key and whose folder is that project's notes folder, or the row a
cloud start finds for its checkout. `moxi notes export list` shows it.

### What the clone is

A plain git clone of a private repo you make, outside the notes root; an empty repo is
fine. notes owns its whole work tree: each export writes `notes/` and the marker and
removes everything else but `.git`. The clone must be on its remote's default branch, the
branch a fresh clone gets, so a branch a session pushed is never written over. A clone of
an empty repo knows no default branch, so it may be on any branch while that is `origin`'s
only one. Each export commits
through repo's committer with the spec `notes/export.<name>`, signed as the snapshot
author, and pushes to `origin` (`--no-push` commits only). repo's committer takes a
bounded number of paths a commit, so a large first export makes several commits, and it
pushes only once nothing is left to commit: the repo never holds a part of the copy. An
export that still has paths left after 100 commits ends `failed` without a push; run it
again. repo's doctor records cover a failed commit or push. Don't commit in the clone
yourself.

notes registers no gates on the export repo. The gates read the private allowlist from
the repo they run in, and the export repo has none, so a gate there would refuse every
file you allowed in the notes repo. The export's own judge reads the notes repo's
allowlists instead.

### On your own git server

An export can live on any host the clone's `origin` reaches. A cloud session gets a
GitHub export as an attached repo. One on your own server it clones over HTTPS from the
catalogue's `url`: the row's `url`, or the clone's `origin` when that is HTTPS, with any
credentials taken out. The session can then read and write every repo its environment's
token for that host can, so give each environment a token that reads and writes only the
exports its sessions should get, such as a per-repo deploy token with write access where
your server offers one. A token with wider reach gives every session of that environment
write access to all of it.

### What stays in an export's history

A session that has an export can read its whole history, so whatever an export ever
pushed stays readable until you replace the repo. notes never rewrites that history. An
export that takes out a file the export already held, for any reason but its deletion in
the notes folder (a new secret found, the folder narrowed, a nested row or project added,
`exclude` grown, binaries turned off, a file now over `max_mib` or the row's limit), prints
`history: <n> files taken out now stay in <repo>'s history`, and `moxi doctor notes`
warns on the row until its clone's `origin` is another repo. A file whose content the
export still carries at another path, as a narrowed folder moves its notes up, isn't
counted.

To clear it: make a new empty private repo, clone it, point the row's `clone` at the new
clone, export, then delete the old repo. A file deleted in the notes folder stays in the
history too, and the same steps clear it. A session started before the swap keeps what it
cloned.

### Running exports

`moxi notes export` prints one line per row, `exported <name>: <files> files, <n> left
out, pushed` (or `clean`, or `committed, not pushed`), or `export <name>: refused:
<reason>` or `failed: <reason>` on stderr, then, indented, a line per file left out with
its rule and the `history:` line when it applies. `--json` prints one array, an object
per row with `name`, `state`, `repo`, `url`, `files`, `left_out` (each a `path` and a
`rule`), `history`, `commit` and `line`. Two exports of one row never run at once: the
second fails with `another export of <name> is running`.

With `export.after_snapshot` on, a snapshot pass that committed exports each row whose
export the commit touched: a path under the row's folder and under no other row's folder
inside it. The timer and `moxi notes snapshot` print each export's lines after the
snapshot's; an ended session's pass prints nothing. An export after a snapshot that ends
refused or failed before repo's committer ran leaves the doctor record `export.<name>`,
which the row's next export that ends exported or clean clears. Off, exports are made
only by `moxi notes export` and by a cloud start. A commit made another way (`moxi repo
commit`, or git by hand) exports nothing until a snapshot or an export runs.

The first export of a large folder judges every file and can take minutes. Run it by hand
before you rely on a cloud start: a start's export judges at most `export.inline_files`
files and otherwise gives the session the export as last pushed.

Other modules reach the exports through notes' interface 2 (`exports()`, `export_for()`,
`export()`, `catalogue()`, `MARKER`, `FORMAT`; see `moxi_notes.api`).

### Notes written in a cloud session

A cloud session that writes under an export's `notes/` folder sends it home on a branch
of the export's repo, and notes lands that branch into the row's notes folder here. What
notes reads, and what a session's tool must keep to:

- **The branch.** `notes-cloud/<id>`, `<id>` made only of `a-z`, `0-9` and `-` (Moxi's
  cloud watcher uses the UTC minute and six hex digits, `20261127t0107-3fa2c1`), one per
  session, holding commits on top of the export's default branch. Only paths under
  `notes/` land; one with an empty, `.`, `..` or `.git` part (`.git` in any case or in
  the forms Windows and macOS read as `.git`) is left out with `notes/unsafe-path`, and
  nothing landing writes or deletes is outside the row's folder. Landing lists these branches on its own; a branch with any other name is
  yours and lands only when you name it.
- **When.** With `export.auto_land` on (the default), every snapshot pass, whether it
  committed or not, lands each row that has pushed, a row at most once every five
  minutes. A snapshot pass runs after an agent's turn and on the timer; with no session
  running here, only the timer runs one, so turn on `snapshot.timer` if notes should land
  while you're away (`moxi doctor notes` warns while it is off). What landing writes is
  committed by the next pass, through the gates and the prepare step like any note, and
  the export after that pass carries it to the export's default branch.
- **What it writes.** For each file the session changed since the export it started
  from: when your file here is unchanged since that export, the session's copy is written
  over it (or the file deleted, when the session deleted it). Unchanged means git would
  stage exactly the export's blob for it in the notes repo, so a file checked out with
  CRLF where git converts line endings still reads unchanged, and so does a file holding
  CRLF that matches the export's blob byte for byte, which `git add` keeps as it is where
  the committed copy holds CRLF; under `action = redact` it
  also means the redaction gives your file back as it is, so a secret that is only on
  your disk is never written over. What is written is the session's copy as git would
  check it out at that path, with your line endings.
- **Changed here too.** Your file is never overwritten. The session's copy goes beside
  it as `<stem>.cloud-<id>.<ext>` (`design.md` gives `design.cloud-20261127t0107-3fa2c1.md`;
  a name with no dot gets `.cloud-<id>` at its end) and waits for you. A later push of
  the same branch replaces that copy while it still holds what landing wrote; once you
  have edited it, the next copy goes to `<stem>.cloud-<id>-2.<ext>`, then `-3`. When the
  session deleted a file you changed here, the file stays and waits as `deleted`.
- **Paths it won't write in place.** A path inside another project's or row's folder
  nested in this one, through a link, into a nested repo, or a name this system can't
  hold goes to `cloud-<id>/<path>` under the row's folder instead, each character the
  system refuses made `_`, and waits as `moved`.
- **Two sessions on one file.** Branches land oldest first, by their first commit not yet
  landed, so the second session's copy meets the first one's landed file and goes beside
  it.
- **A branch from somewhere else.** A branch whose commits don't start from this export
  (its base holds no marker naming the row) is skipped with a line, and not tried again
  until it moves.

`moxi notes export waiting` lists each item: its kind (`conflict`, `moved`, `deleted`),
its path, the original's, the branch, the commit and when, and what to do. An item clears
by itself once you remove its file (merged into the original, or moved where it belongs),
or, for `deleted`, once the original is gone; `--done PATH` clears one by hand. `moxi
doctor notes` warns while any item waits.

`moxi notes export land NAME` runs the same landing for one row now, whatever
`export.auto_land` says and with no five-minute wait. Without `--apply` it fetches the
branches and prints what it would write, delete, move and list, and changes nothing in
the notes folder. With `BRANCH` it lands that branch whatever its name, its beside names
using the branch name lower-cased with each character outside `a-z`, `0-9` and `-` made
`-`. `--json` prints one object per branch: `branch`, `tip`, `base`, `written`,
`deleted`, `waiting` (each with `kind`, `path` and `original`), `left_out` and `line`.

Each landed branch prints `landed <name> from <branch>: <n> written, <d> deleted, <k>
waiting`; the timer and `moxi notes snapshot` print it after the exports' lines. A fetch
that fails prints `land <name>: failed: <git's line>` and leaves the doctor record
`land.<name>`, which the row's next landing that reaches the remote clears. git checks
each object it fetches (`fetch.fsckObjects`), so a branch whose tree git refuses fails to
fetch; the row's other branches are fetched one at a time and still land, and the
refused one prints `land <name>: failed: <branch>: git fetch: <git's line>` and keeps
the record until it is fixed or deleted. Landing
fetches into the clone's `refs/moxi-land/` and never checks the clone out or pushes.
While it writes, a file goes first to `.<name>.moxi-land-<6 hex>.tmp` beside its target;
a snapshot pass leaves such a file out, and the row's next landing removes one a cut-off
landing left.

**An export with no row here.** A session can pull an export by its repo or URL. Its
notes land only on a machine with a row for that repo; where no machine has one, the
session's branch is the only copy.

**Deleting a landed branch.** Landing never deletes a branch, so branches pile up in the
export repo and every later clone fetches them. Once `moxi notes export waiting` lists
nothing from a branch, delete it from the row's clone with `git push origin --delete
notes-cloud/<id>`. Replacing the repo (see "What stays in an export's history") clears
them all.

## A notes folder as it stood at a moment

Another module can ask notes for a read-only copy of a notes folder as it stood just
before a moment, so a test can run against the notes that existed then and nothing
written since. It is notes' interface 3, `tree_at(at, source_dir, dest, *, exclude=())`
in `moxi_notes.api`, with no command of its own.

Nothing changed at or after the moment reaches the copy, but by the three routes named
below for a folder in no git work tree, and every file the folder holds that the copy
lacks is listed with why.

- **A folder in a git work tree** is copied from one commit of the work tree's `HEAD`: the
  newest on its first-parent chain with no commit beneath it, itself included, whose
  commit or author time is at or after the moment, so a commit dated before the moment
  on top of a later one is passed over. Its files are written from git's own objects,
  byte for byte: no attributes file (the repo's `.gitattributes`, `.git/info/attributes`
  or your global one) drops or changes any. The copy holds no `.git` and nothing
  committed later, and the work tree and its history are only read. Notes written after
  that commit and before the moment are missing; the result says how long that gap is
  (`lag_s`), and `in_commit` is false when the commit holds nothing at the folder's
  place. Files git holds at the folder's place that the commit lacks are left out as
  `committed-later` when `HEAD` holds them (committed after that commit), or
  `uncommitted` when only the index does (staged, never committed). Files git doesn't
  track are left out as `untracked`, or `ignored` when a git ignore rule covers them. A
  work tree with no such commit is refused, and so is a folder in a work tree where git
  can't be run or fails: it is never copied as a plain folder.
- **A folder in no git work tree** is copied file by file. A file is copied only when every
  time the system keeps for it is before the moment: its modification time, its last
  change of any kind (which a copy into the folder sets, and a move too on the common
  file systems, NTFS included) and its creation time where the system keeps one. Any
  other file is left out as `changed`, since its earlier text is unknown, and so is one
  that changes or is replaced while it is copied, or whose folder is replaced (a folder
  replaced before its files are listed is itself listed, as `changed` or `symlink`). So a
  file only renamed, or whose attributes changed, after the moment is left out as well.
  Two routes still copy a file put in the folder after the moment, because all its times are older: a whole folder
  moved in, on any system, which changes the moved folder's times but not its files', and
  a file moved in on a file system where a move sets no time. Such a file's bytes date
  from before the moment; only its place in the folder is later. By a third route the
  bytes can be later than the moment: FAT and exFAT keep no time of last change of any
  kind, so a file rewritten there after the moment can be copied with its new text when
  its modification time is set back, and on FAT32, whose times go in steps of 2 seconds,
  when it was rewritten less than 2 seconds after the moment. On Linux, a file another
  program holds a lease on (a file server may) is waited for, up to 50 seconds; a lease
  kept longer fails the copy with an error that names the file.

`exclude` takes globs under the folder, as an export row's `exclude` does. Excluded files,
symbolic links, anything that isn't a plain file (a submodule, a pipe) and names this
system can't hold are left out too, and the result lists each with why (`excluded`,
`symlink`, `special`, `unwritable-name`). The copy's files are made read-only, and its
folders too but on Windows, which keeps no read-only bit on a folder.

## Doctor

`moxi doctor notes` shows these rows:

| row | ok | otherwise |
|---|---|---|
| `root` | the notes folder, a git work tree's top | `off` for a folder notes leaves alone; `warn` when missing before setup, when it is no git repo, or when it is inside one below its top (snapshots and gates off); `fail` when missing after setup or when Git registrations can't be read |
| `snapshot` | a trigger is on, and the saved spec equals notes' config | `off` with `snapshot.session_end` and the timer both off; `warn` when the saved spec differs or none is saved |
| `gates` | both gates registered and enabled in the notes repo | `fail` when either is missing or disabled |
| `filter` | under redact: the driver, its attribute and its interpreter in place, not required | `fail` when one is missing under redact; `warn` for `required = true`, a driver written for another interpreter, or leftovers under leave-out |
| `allowlist` | both files read, each where secrets accepts it | `fail` on a line that can't be read, or a git dir with no private allowlist; `warn` for a `.secrets-allow-private` at the root |
| `topics` | with projects: every topic's folder exists and holds no `.git` | `warn` for a missing folder or a `.git` in one; `off` without projects |
| `exports` | every export row keeps its rules and its clone is on `origin`'s default branch; each row's last push and last landing | `fail` naming each row with a problem; `warn` while a row's remote holds files an export took out (see "What stays in an export's history"), while a row has waiting items from cloud sessions or its last landing failed, and when `export.auto_land` is on, `snapshot.timer` off and a row has pushed; `off` with no rows |

The fix for each setup row is `moxi notes setup`. When the folder is missing and
setup has never run, run `moxi install notes`. If setup has run, make the folder
again or set another root, then run `moxi notes setup`, which also fixes a folder
that is no git repo, or that is inside one below its top.

## Settings

`moxi config notes` shows every key; each is read where it is used, so an edit takes effect
at the next read.

| key | default | what |
|---|---|---|
| `root` | `~/notes` | the folder that holds your notes; a git repo for snapshots |
| `prefix` | `""` | a subfolder under the root for the computed folders, topics and inbox, such as `work` |
| `exclude` | `[]` | folders whose sessions get no notes directory |
| `action` | `leave-out` | what a commit does with a file that holds a secret: `leave-out` or `redact` |
| `sets` | `["credentials", "private-names"]` | the secrets sets that judge a file and a commit author; a message and a new file name take credentials only; when private-names is left out, a push to a remote that reads without credentials is judged with private-names as well |
| `max_mib` | `10` | the largest file a snapshot takes and a gate reads |
| `types` | `doc-types.toml` | the document types file, relative to the root |
| `snapshot.session_end` | `true` | snapshot when an agent turn or session ends |
| `snapshot.interval_minutes` | `15` | at most one snapshot commit per this many minutes |
| `snapshot.push` | `""` | the remote snapshots are pushed to; empty means none |
| `snapshot.author_name` | `moxi notes` | the name on snapshot commits |
| `snapshot.author_email` | `""` | the email on snapshot commits; empty means one per machine at `moxi.invalid` |
| `snapshot.timer` | `false` | also snapshot every 15 minutes outside sessions |
| `handoff.type` | `""` | the `type` in the header of a handoff a Claude app files; empty leaves it out |
| `guard.home_paths` | `false` | the home-paths guard: tell an agent when a note it writes spells your home folder or login; off, nothing warns |
| `export.include_binaries` | `false` | whether an export takes binary files when its row doesn't say |
| `export.max_file_mib` | `0` | the largest file, in MiB, an export takes when its row doesn't say; `0` sets no limit of the export's own |
| `export.after_snapshot` | `true` | after a snapshot pass that committed, export each row whose export the commit touched |
| `export.inline_files` | `500` | the most files an export inside a cloud start judges; a row with more is given as last pushed |
| `export.auto_land` | `true` | after each snapshot pass, land the branches cloud sessions pushed to each export's repo, a row at most once every five minutes; off, only `moxi notes export land` lands them |

The export rows are notes' `exports` table, which `moxi config notes` lists too (see
"Exports").

## Uninstall

`moxi uninstall notes` removes the clean filter's driver and attribute from the notes repo;
repo removes the two gates and the saved spec. Your notes folder and its history are never
touched, nor are the export clones and their repos.

## In the Claude apps

With its `connector` and `secrets` extras, notes serves the Claude apps through the
connector, Moxi's public MCP host: three read-only tools, `handoff`, which files
handoffs of a chat into your notes, and the `last-handoff` section of the connector's
`startup` tool:

```sh
moxi install notes --with connector,secrets
```

That installs `moxi-notes[connector,secrets]`. The `connector` extra brings the host
and python-stdnum, the validators secrets' personal-data set runs with. secrets itself is
one of notes' dependencies, so with `connector` alone the tools redact with every chat
set; the `secrets` extra names the personal-data set and adds nothing more. While secrets
or one of its chat sets can't run (python-stdnum removed, say), every tool refuses
`redaction-off` and the `notes redaction` row of `moxi doctor connector` says why. The
provider needs connector 0.1.2 and provider interface 5, whose file kit holds the path
rules, the safe read and the search, which the `connector` extra brings. An older
connector cannot load notes' connector tools or keyed section.

The tools read only your notes root, the `root` setting, read at each call. Every path
they take or give is relative to it.

**`list_notes`** lists one folder: its folders by name, then its files newest first, each
with its size and when it changed. Inputs: `folder` (left out for the top) and `skip`
(entries to pass over). At most 200 entries a call, with `more` saying how many are left;
`hidden` counts the entries kept out of the chat.

**`read_note`** reads a text file a page at a time. Inputs: `path` (required) and
`from_line` (default 1). A page holds at most 400 lines and 40,000 characters, and a line
longer than 4,000 characters is cut there, the cut said. The note is read whole, at most
2 MiB, put through the chat redaction whole, and only then split into lines and cut into a
page, so line numbers count the text as shown: a redacted block of several lines is one
line. The answer gives `lines_total`, `from_line`, `to_line`, `next_line` (null at the
end) and `redactions`. A note secrets couldn't scan in time is refused `unscanned`, never
shown.

**`search_notes`** finds notes by words in their path or text. Inputs: `words` (one to
eight words of letters or digits, every one of which must match a whole word, case
ignored and the accents of Latin letters folded as memory's index folds them, so `cafe`
finds `café`; no other form of a word is found) and `limit` (1 to 20, default 10). The walk opens text files of at most 1 MiB,
never follows a link, never enters a dot folder, `node_modules` or `__pycache__`, and
stops 6 seconds after the call began. Notes whose path holds a word come first, then the
newest. Each candidate is then read again, put through the chat redaction, and kept only
when every word still matches its path or its redacted text, until `limit` hits or 16
seconds after the call began. Each hit gives its `path`, when it changed, and `line`: the
first line of the redacted text holding a word, cut at 300 characters, or null when only
the path matched. `files_read` counts the files the walk read whatever the words, and
`cut` says a time limit stopped it. A note secrets couldn't scan is left out. So neither a
hit nor a count confirms a value the answer hides.

**Text files only.** A file with a NUL in its first 8 KiB, or a PDF, is refused
`not-text`: secrets reads text, so nothing else can be redacted. A file over the size cap
is refused `too-large`.

**Path rules.** Each tool judges a path the same way before it reads:

- It must be relative to the root, with no `..` part, no `~`, no backslash and no NUL
  (`bad-path`).
- A part that starts with `.` (where tools keep their config and credentials), a path
  secrets names a secret file (`.env*`, `*.pem`, anything under `.ssh/` and the rest of
  its list), and a path the chat redaction would change are kept out (`blocked`). A path
  goes back to the chat as it is, so one the redaction would change is never offered.
- Links are followed, and the target must still be under the root (`outside-root`); the
  rules above run again on the path the link leads to.
- Only a regular file with one hard link is read (`not-a-file`, or `blocked` for a second
  link, which could be a secret file linked in from elsewhere).
- The file read is the file judged: it is opened without following a link, and a file
  swapped between the check and the read is refused `changed`.

`list_notes` never offers an entry `read_note` would refuse for its name or kind; those
are counted in `hidden`. No refusal text names the path it refuses.

**`handoff`** files a handoff of the chat as one note when you ask for one, and only it
writes. A handoff is cumulative: it restates everything decided, done and still open in
the conversation so far, and the follow-ups, so the newest one alone is complete. Its
description tells the app to call it only when you ask, and never on its own; nothing
notes or the connector puts before a chat tells it to call `handoff` unasked. Its hints
say it isn't read-only, so a Claude app asks before each call unless you set `handoff` to
always allow; the prompt confirms that you asked. If you want handoffs filed without
asking each time, write that into the Claude app's own instructions in your own words;
Moxi ships no wording for it, and the tool can't tell such a call from one you asked for
aloud. An instruction to file after every reply in a fast chat can pass the identifier's
hourly cap below, and then calls under that identifier are refused until the hour's
oldest filing ages out. Inputs:

- `identifier` (required): the same validated Moxi identifier the chat passes to
  `startup`;
- `request` (optional, up to 300 characters): your own words asking for it, or their
  first 300 characters; empty when the app has none to give;
- `title` (required, up to 120): what the conversation is about;
- `decided`, `done` and `open`: lists of up to 30 items of up to 300 characters each;
- `follow_ups`: up to 30 of `what` (up to 300) and `who` (up to 64, optional);
- `projects`: up to 5 project keys, kept as given;
- `notes` (up to 1,000): anything else.

At least one of the four lists must hold an item, and the whole input is at most 12,000
characters, so it stays a summary, not a transcript; as a conversation grows, the app
merges older items. Every string goes through the chat redaction before anything is
written, and each field but `notes` is made one line first. With projects installed, a
key projects doesn't know is named in one line of the note; without projects, no key is
checked.

The note lands under **`chat-handoffs/by-identifier/id-<identifier>/`** in your base
folder (the root, plus `prefix` when set), named
`<YYYY-MM-DD>-<HHMM>Z-<slug>.md` for the time the call began, in UTC, and a slug of the
title; a name already taken gets `-2`, `-3` and on, and no file is ever overwritten. Every
handoff's path, relative to the root, is at most 180 characters and one the redaction
leaves as it is, so a chat's start can show it whole: the slug is cut to fit, or left out
(`<YYYY-MM-DD>-<HHMM>Z.md`). A `prefix` that, together with the identifier directory and
the shortest file name, leaves no room inside that bound refuses the call `long-path`;
longer identifiers leave less room for the prefix. A prefix whose path redaction changes
also refuses. Set a shorter, plain prefix. Its header holds the usual keys (`description`
is the title, `tags` is
`[handoff]`, `project` the first key), then `projects`, `identifier`, `filed_at`, `filed_by` (the
sign-in's label), `request` when given, and `digest`, a hash of the body;
its body holds the title, then the lists under `Decided`, `Done`, `Open`, `Follow-ups`
and `Notes`, an empty one left out. The digest covers the body only, the conversation's
state, and nothing of when the handoff was filed or how it was asked for. The resolver
reserves `chat-handoffs` as it does `topics` and `inbox`: no session's computed notes
folder lands there.

The header's `type` comes from the setting `handoff.type`, empty by default, since the
types are your own vocabulary. While it is empty the header has no `type`. Set it to a
type of your types file whose homes cover the chat-handoffs folder, and `moxi notes
validate` checks handoffs as that type; it still reports `projects`, `identifier`, `filed_at`,
`filed_by`, `request` and `digest` as unknown keys, which a types file can't declare.

A call whose state (its digest) is the same as that identifier's newest handoff filed in
the last hour answers that note's path with `already_filed` and writes nothing, whatever its
`request`, so a retried call files once and a second ask with nothing new adds no file. A
conversation that comes back to an earlier state files a new handoff, so the newest is
always the latest state.

**One cap per identifier, a backstop.** When the selected identifier's folder already
holds 90 handoffs filed in the last hour, whatever their title, a call is refused
`too-many`, and the refusal says
when the next can be filed. Nothing a call says of itself (its title or request) changes
the cap, since any chat can say anything; a call answered `already_filed` or refused isn't
counted. You ask for a handoff with a message of your own, so asked use, even across
several chats at once, stays far under it; it holds a chat that calls `handoff` in a
loop. Such a loop can fill it, and then every call under that identifier, your asks
included, is refused while it keeps calling and for up to an hour after; the call log lists each
handoff, and nothing filed is lost, since the next handoff restates everything.

The note is put in place only before 15 seconds from the call's start; past that nothing
is written and the call refuses `too-late`. A `timeout` from the limit below means it most
likely wasn't filed, and calling again files it once. The answer gives the note's `path`,
which `read_note` takes, the `counts` of each list, `redactions` and `already_filed`.

**The keyed `last-handoff` section.** Each `startup` call shows only the newest checked
handoff from the last 7 days under exactly the identifier the chat passed:

```text
Filed Nov 25, 21:40 UTC: Startup design. Also 3 more open and 2 more follow-ups.
read_note path: home/chat-handoffs/by-identifier/id-example/2026-11-25-2140Z-startup-design.md.
Open: who checks the cap
Open: the voice timing
Follow-up: tell the lead (user)
Follow-up: rerun the check
```

The first line gives when it was filed, to the minute in UTC, and the title, cut to 120
characters, with a count of the items not shown; the second gives the `read_note` path;
then up to four open items and follow-ups appear, each cut at 200 characters. A file
counts only when it is directly inside the selected identifier's folder and its
`identifier`, `filed_at` and body digest check out. A hand-edited or misplaced file is
skipped. The section opens at most 20 candidates, newest first.

There is no fallback to another identifier, project, agent, seat handoff, the globally
newest chat handoff, or a legacy flat file. With no exact match, startup says no handoff
exists for that identifier and to start fresh. `read_note` reads a matching handoff
whole; startup itself files nothing.

Flat files directly under `chat-handoffs/` are legacy. They remain readable and are
never deleted or selected by startup. Preview an explicit assignment with
`moxi notes handoffs migrate --identifier IDENTIFIER PATH...` or `--all`; add `--apply`
to copy checked files into the keyed folder with the identifier in the header. Existing
destinations are left alone, matching copies make retries idempotent, and the source
files remain in place.

**Chat handoffs and seat handoffs.** notes keeps two kinds of handoff, the same thing for
two kinds of session: what one session leaves for the next. A seat handoff is written by
an agent session for the next session of its seat, in the `handoffs/` folder of that
session's notes directory (`moxi notes handoffs dir`), and the launcher points the next
session at it. A chat handoff is filed by an assistant-app chat through the connector's
`handoff` tool under `chat-handoffs/by-identifier/id-<identifier>/` at your base folder,
since a chat spans projects, and startup returns it only to the same identifier. Neither
reads the other's folder, and `chat-handoffs` is never a session's notes directory.

**Redaction.** Every text an answer holds goes through secrets' `chat_redact`, which
redacts with its chat sets (`credentials`, `broad` and `personal-data`) in strict mode,
before any cut. Paths aren't redacted, since a path the redaction would change is never
shown. The snapshot gates' sets and their `action` don't apply here.

**Limits and refusals.** At most two calls of notes' tools run at once; a third waits up
to 5 seconds and then refuses `busy`, and a call still running at 20 seconds refuses
`timeout`. Refusals: `no-root` (the root is missing or isn't a folder), `bad-path`,
`blocked`, `outside-root`, `not-found`, `not-a-file`, `not-a-folder`, `not-text`,
`too-large`, `changed`, `past-end` (a `from_line` past the last line), `bad-words`,
`unscanned`, `redaction-off`, `busy` and `timeout`; and for `handoff`, `bad-input` (the
text names the field and its bound), `empty`, `too-many`, `long-path`, `too-late` and
`write-failed`. A `handoff` refusal writes nothing.

**Status.** `moxi connector status` and `moxi doctor connector` show a `notes root` row
(the root, or why it can't be read) and a `notes redaction` row (whether the chat sets
load, and secrets' engine; a warning on the fallback engine, where a long note may come
back unscanned).

**The call log** records `entries` and `hidden` for `list_notes`; `note` (the path
relative to the root), `from_line`, `lines` and `redactions` for `read_note`; and
`words` (how many), `hits`, `files_read`, `confirmed`, `unscanned` and `cut` for
`search_notes`; `note`, `items`, `redactions` and `already_filed` for `handoff`; each
with `refusal`. `note` is the one field that names what was read or filed, so you can see
afterwards which notes a chat opened or wrote. It never holds the words searched for or text
read or filed.

What a chat that reads these tools can do with what it read, and what redaction doesn't
catch, is in the connector's
[docs/security.md](https://github.com/CodeManEthan/moxi/blob/moxi-notes-v0.1.3/packages/connector/docs/security.md).
Read it before you turn the tools on.

## Install

Linux, Python 3.12 or later, git 2.39 or later, and [uv](https://docs.astral.sh/uv/).
Each snapshot is one short background process at most once a minute, plus at most one
sleeping process per notes root waiting to commit an ended session's last edits, and,
while the remote fails, one sleeping push retry per recent commit. A snapshot that
commits in an exported folder runs that export in the same process.

```sh
uv tool install moxi
moxi install notes
```

The first line installs `moxi`, Moxi's core, which provides the `moxi` command; the
second adds notes with turns, repo and secrets, which it requires, and runs its setup.
The repository's README, at [CodeManEthan/moxi](https://github.com/CodeManEthan/moxi),
covers the `moxi` command and lists the other modules.

notes also has macOS and Windows code, which the repository's CI tests without gating and
nobody runs yet, so treat both as untested. On Windows (Git for Windows) the clean filter
runs through Git for Windows' `sh`, and paths compare without case. On macOS a path
spelled in another case than your home gets no computed folder, and Apple's git 2.39 runs
the gates through repo's shim mode.

## Dependencies

`moxi`, Moxi's core; `moxi-turns`, which calls the start line and the snapshot trigger
and runs the home-paths guard;
`moxi-repo`, the committer and the git hook runner; and `moxi-secrets`, the pattern sets.
The `projects` extra (`moxi-projects`) adds a project's own notes folder, the `topic` kind
and projects' remove check. The `connector` extra adds `moxi-connector`, the public MCP
host, and python-stdnum, which secrets' personal-data set runs with, and serves the
tools of "In the Claude apps". The `secrets` extra names that set,
`moxi-secrets[personal-data]`, and adds nothing `connector` doesn't. notes reads every other module through its Python API and
parses no module's printed output.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-notes-v0.1.3/packages/notes/LICENSE).
