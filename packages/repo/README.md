# moxi-repo

Moxi's repo module does two jobs for the git repos you name.

1. **It runs git hook pieces.** Other modules declare *pieces*: a Python function that runs
   on one git event, such as a gate that refuses a commit adding a secret. You add a piece
   to a repo by its path. On git 2.54 and later repo writes one hook entry per event into
   that repo's git config and git runs it, then the repo's existing git hook. Below 2.54 it
   writes one small shell script (a shim) per event that runs the pieces, then the existing
   git hook, which it has moved aside. Either way one Python process per event runs every
   piece for that event, importing only the pieces it runs.
2. **It is the one committer.** `moxi_repo.commit(spec)` stages the paths a spec names,
   lets a prepare step drop paths, commits those paths alone with the git hooks running,
   and pushes. A spec can be saved in the repo and run by `moxi repo commit`.

repo also ships four pieces of its own. `repo/commit-rules` checks a commit message's
trailers and refuses tags you define. `repo/commit-proof` refuses a commit whose message
lacks the line `moxi repo rules` prints for the staged tree, so a committer has to run
that command, and see the repo's rules, before each commit. Its companions,
`repo/commit-proof-replay` and `repo/commit-proof-record`, preserve proof after Git
rewrites or makes a commit. The two main pieces are in no repo until you add them; adding
commit-proof adds both companions.

Repo interface 3 also gives other modules one policy-free read of what commits or the
index add. `moxi_repo.api.read_added(git, ...)` accepts the caller's git function, so a git
hook keeps its working directory, index and environment. It returns ordered `Added`
batches with only the parts the caller asks for: commit headers, the whole message, added
lines, new paths, or changed file blob ids (a gitlink, a submodule's commit, is no file and
is left out). A source can be revision arguments, exact
commits, pre-push ref updates, or the index against HEAD and further bases. Literal index
path filters are supported. For ref updates, `url=` names the one address to ask.

`moxi_repo.api.outgoing(git, remote, updates, url=None)` lists the commits a push sends:
those reachable from the pushed tips and not from a branch or tag the address the push goes
to lists, asked at that push, nor from a ref's old tip that git was given and this repo
holds. With no `url` every push address of the remote counts. A clone that is behind
fetches the listed tips it lacks (objects only; no ref changes). An address that doesn't
answer is asked again after 2, 10 and 30 s within one budget of 90 s, so a person can be
asked to sign in up to four times (a passphrase, a touch key, a name and password); then the
push goes on when every ref pushed moves on from a tip this repo holds, and else
`Unanswered` names the address, git's reason and the command to run.
`moxi_repo.api.in_parts(commits, address)` hands commits out 200 at a time and, on a longer
push, says on stderr how many it checks and how far it is. `shown_url` and `redacted` show
an address, or git's text about one, without its userinfo. A git hook piece's `ctx.git`
ends the whole process tree at its time limit on Windows too.

`moxi_repo.api.reads_anonymously(url)` says whether a remote can be read with no
credentials: it asks the URL's https form with `git ls-remote`, with no credentials and
no user or system git config, and gives True, False or None when the answer is unknown.

The reader applies no secrets sets, allowances or refusal policy. It reads the objects a
push sends, with replacement refs, renames, text conversions and external diff drivers
off; a rename is therefore a deletion and an addition. Merge lines and new paths remain
only when they are added against every parent. A new path is numbered by its place among
the new files of the first diff (the first parent's, or the index's against HEAD), so a
path a merge drops leaves a gap. Headers and messages keep their stored bytes
as UTF-8 with surrogate escapes. Each batch says whether Git converts the whole commit
from its declared encoding, which the reader asks Git itself. With headers, the reader
also asks Git for the author and committer as `git log --format=%an <%ae>` and
`%cn <%ce>` print them in the caller's output encoding (`to`, UTF-8 by default);
`identity(batch, "author")` returns that text. Git's own encoding names, conversions and
fallbacks therefore hold: an encoding Git doesn't know, or a byte that cannot be
converted, leaves the commit stored as-is instead of breaking a scan, and text that
cannot reach `to` stays UTF-8. `FileChange`, `parse_patch`,
`ReadError` and its compatibility name `ScanError` are part of the same interface.

Repo interface 6 adds `moxi_repo.api.scan_push(git, commits, address, scan, max_bytes=None)`.
Pass ordered commit IDs, such as those from `outgoing`. The scanner works in batches of
200 commits and scans the whole changed blob once per path and blob pair. It also scans
commit messages and new file names. Your `scan(text, place)` returns an iterable of
`ScanMatch` objects and a bool indicating an incomplete scan. The place is the file's
path, `ScanPlace.MESSAGE` or `ScanPlace.NAME`. Supply hit objects that are safe to print.

The returned `PushScan` holds findings, blobs over the optional byte cap and whether any
scan was incomplete. Each finding includes the commit, kind, printable location and your
hit. Its matched text is available in memory and excluded from repr and equality. A
failed Git read raises `ReadError`. For direct reads, `blob_sizes` returns blob sizes,
`blob_contents` returns whole object bytes and `read_blobs` returns blob bytes and the sizes
of any blobs over the cap. These three readers raise `BlobReadError`, a `ReadError` subclass.

```sh
moxi repo git-hooks available                    # the pieces installed modules declare
moxi repo git-hooks add ~/src/app notes/secret-gate
moxi repo git-hooks list                         # every repo repo has written to
```

## Git hook pieces

### The commands

- `moxi repo git-hooks [list] [PATH] [--projects] [--json]` lists each repo repo has
  written to, or the one at PATH: git's version and the mode, each event's pieces in
  order (id, fail policy, enabled, settings), the existing git hook, and problems. Its
  JSON also gives the doctor records repo has open for each repo, and each event's
  `command`: the text git runs for it as repo wrote it (the config entry's command, the
  shim or the launcher).
- `moxi repo git-hooks available [--json]` lists the pieces installed modules declare: id,
  event, fail policy, the settings each takes, and one line about it.
- `moxi repo git-hooks add PATH [PIECE...] [--mode auto|config|shim] [--set KEY=VALUE]...`
  registers pieces in the repo at PATH. With no piece it only adds the repo to repo's index.
  `--set` sets a named piece's setting in that repo: every `--set` for one key in one call
  together give that key's whole list of values, replacing what the repo had; `--set KEY=`
  alone removes the key; keys you don't name are kept. The key is matched ignoring case.
- `moxi repo git-hooks remove PATH [PIECE...]` removes pieces; with none, everything repo
  wrote to that repo. On a path that no longer exists it drops the repo from the index,
  unless git still has that repo in another work tree: then it names the command to remove
  it there, with the repo's main work tree, exits 1 and removes nothing. It drops the repo
  too where an indexed repo is gone and its path is now inside another repo, which it
  leaves alone.
- `moxi repo git-hooks enable|disable PATH PIECE` turns one piece on or off in one repo. A
  disabled piece stays registered, with its settings. An event whose pieces are all
  disabled, or all removed, loses its hook entry or shim, and in shim mode the existing git
  hook moves back.
- `moxi repo git-hooks refresh [PATH]` reads the declarations, git's version and the
  interpreter again, and rewrites every hook entry, shim and launcher of one repo or of
  every indexed repo. It keeps each piece's `enabled` key and settings.

- `moxi repo rules [PATH]` prints what a committer in the repo at PATH, or in the one you
  are in, must know: see [The command `moxi repo rules`](#the-command-moxi-repo-rules).

PATH is a path inside the repo. With the projects module installed it may also be a
project key; see [Projects](#projects).

Exit codes: 0 done; 1 a git or config failure, or `refresh` found a problem; 2 a usage
error, such as an unknown piece or a path that isn't a git work tree; 3 refused: a
declaration repo refuses, git older than 2.39, or a shim that can't be placed; 75 another
command is changing the same repo's hooks and didn't finish within 10 seconds (each holds
`moxi-repo/hooks.lock` in the repo's common git dir while it writes). A refused command
writes nothing.

### Where things live

Everything repo writes for a repo is in that repo's own local git config, which git never
tracks: the mode, each piece's registration and settings, and the hook entries. Every
worktree of the repo shares it, and `git config --get-regexp '^moxi-repo\.'` shows it:

```ini
[moxi-repo "piece.notes/secret-gate"]
	event = pre-commit
	target = moxi_notes.gates:pre_commit
	fail = closed
	order = 20
	enabled = true
```

So the git hook needs nothing outside the repo to run its pieces: an editor or a GUI
committing with another environment runs the same ones. repo also keeps an index of the
repos it has written to, for listings and `refresh`; the git config is the truth, and
`moxi repo git-hooks add PATH` puts a repo back in the index. The index knows a repo by its
common git dir and lists it by its main work tree, whichever worktree you named it from, so
removing a linked worktree doesn't lose it; a repo is gone only when its git dir is.

### How pieces run

Pieces of one event run by their `order` (0 to 99), then by id. Every enabled piece runs
even after one refuses, and every refusal prints, as git does with its own config hooks.
The repo's existing git hook runs after the pieces. Output goes to stderr:

```text
repo: pre-commit refused by notes/secret-gate: notes/plan.md adds a token (github-token)
```

Each piece declares a fail policy:

- **closed**: if it raises, or its function can't be imported, a pre-* or commit-msg event
  is refused with one line naming the piece and the command that turns it off.
- **open**: if it raises, the event goes on, one line prints, and a doctor record is kept.

On post-* events git ignores the exit status, so a piece that breaks there prints one line
and keeps a doctor record whatever its policy. The git hook exits 0 when the pieces passed,
3 when one refused, and 1 when a closed piece broke; git treats any non-zero as a refusal.

Each hook entry, shim and launcher starts with a guard that checks the interpreter and
repo's runner file still exist, without starting Python. When one is missing it prints one
line, such as

```text
repo: git hooks can't run here: /home/you/.local/share/uv/tools/moxi/bin/python is missing; run: moxi install repo (or: moxi repo git-hooks remove /home/you/src/app)
```

and refuses the event only if a closed piece is enabled for it.

### What the git hooks keep

Each piece that refuses or breaks leaves one record in the repo's history,
`<common git dir>/moxi-repo/hook-history/<YYYY-MM-DD>.jsonl`, one JSON line per piece and
one file per UTC day. A commit two pieces refuse makes two. A run that refuses nothing and
breaks nothing writes nothing.

A record holds the time, git's name of the event, the piece's id, and `refused` or
`broke`. Nothing of a file's content is kept, and nothing of what a piece prints. On a
refusal it may hold three things more, each only when the piece hands it over apart from
its printed lines: the key of a reason the piece declares (below); one file name, kept
only when the git hook's own index holds exactly that path; and one line the piece vouches
for, kept as its first line, without control characters, cut at 200 characters. On a
break that raised it holds the exception's class name, never its message; on a commit
repo's committer makes, the spec's name.

The history is written after every piece has run and every line has printed, and it
never changes the git hook's answer: when the record can't be written (a full or
read-only disk, a folder you can't write) the git hook says so in one line,
`repo: this couldn't be kept in the repo's history (PermissionError)`, and exits as it
would have. On Windows a git hook can wait for another's one line, and a folder it can't
write adds about a second to a refusal.

The history belongs to the repository: linked worktrees share it, it moves with the
repository and goes when it is deleted, and a fresh clone starts without one. Only the
account that owns the git folder keeps a history there. So a refusal under
`sudo git commit` isn't kept, and the git hook says
`repo: this couldn't be kept in the repo's history (the git folder belongs to another account)`.
On a mount where your own repository reads as another account's (some network and FAT
mounts), no history is kept and each refusal prints that line. The folder and its files
are readable by the owner alone.

Thirty days are kept. A file whose UTC day is more than 31 days back is deleted whole by
the run that starts a new day's file, and by `git-hooks add`, `disable` and `refresh`, so
also by each `moxi install repo`. A day's file takes no more records once it holds 128 KiB,
about 900 records, so a repo's history stays near 4 MiB.

Not in the history: your own git hook, which git or the shim's shell runs after the
pieces, so repo never sees how it ended; a git hook that couldn't start; and one whose
registrations git couldn't read. The Git hooks page shows those two as problems.

### Modes and git versions

repo needs git 2.39 or later. `add` and `refresh` pick the mode from the git on PATH:
**config** mode (hook entries in git config) on git 2.54 and later, **shim** mode below.
`add --mode config|shim` pins a repo's mode and `--mode auto` unpins it; the config key
`git_hooks.mode` sets the default for repos that pin none. After a git upgrade, `refresh`
moves an unpinned repo from shims to hook entries and puts the existing git hook back.

A config-mode repo committed to by a git older than 2.54 runs no pieces at all. That can
happen with two gits on one machine (Apple's and Homebrew's, or a GUI that bundles its
own). Shim mode works under every git, so pin `--mode shim` where that is a risk.

In shim mode an existing git hook moves to `<event>.local` beside the shim, and the shim
runs it after the pieces with the same arguments and stdin, also when the guard stops the
pieces, as git does in config mode; `remove` moves it back. If
`core.hooksPath` later points somewhere else, `refresh` and `remove` take repo's shims out
of `.git/hooks` and move each hook it moved aside there back, and `git-hooks list` names
any left. repo refuses to place a shim where an `<event>.local` that it didn't move is
already there. A
shim is known by its first comment line, so `refresh` rewrites it in place even after
another tool renamed it (`pre-commit`'s installer renames it `.legacy` and still runs it;
lefthook renames it `.old` and doesn't). `git-hooks list` shows a shim that another tool
replaced or renamed.

`refresh`, which every `moxi install repo` runs, puts repo's shim back where another git
hook replaced it, moving that hook to `<event>.local` so that both run, and rewrites every
hook entry in config mode. So overwriting a shim or an entry doesn't stop repo in a repo for
long: to stop it, use `moxi repo git-hooks disable PATH PIECE` or
`moxi repo git-hooks remove PATH`.

### Hook managers and the chain line

In config mode a hook manager that owns `core.hooksPath` (husky) or writes `.git/hooks`
(pre-commit, lefthook) keeps working: git runs repo's entry, then the manager's hook. git
runs the manager's hook even when a piece refused.

In shim mode with a hooks directory outside the repo's git dir (a `core.hooksPath` such as
`.husky/_`, a tracked `.githooks/`, or a directory other repos share), repo writes nothing
there. It writes a launcher, `<git common dir>/moxi-repo/hook`, which git never tracks,
and prints a **chain line** for you to add to the manager's hook for each event:

```sh
h="$(git rev-parse --path-format=absolute --git-common-dir)/moxi-repo/hook"; if [ -f "$h" ]; then sh "$h" pre-commit "$@" || exit 1; fi
```

The line names no path of your install. On a clone without the launcher (a teammate, a CI
job) it does nothing and the commit goes on; where the launcher is, the pieces run and a
refusal stops the hook's later lines. For an event with stdin (pre-push) the printed line
saves stdin first, so the lines after it still read every ref; put it before any line that
reads stdin. `git-hooks list` says "chain line needed" until the line is there. Under
husky 9, whose hooks directory is `.husky/_`, the line goes in `.husky/<event>`, the hook
you edit: husky writes the files in `.husky/_` again on its next run, and they run yours.

### Skipping the git hooks for one command

Pieces are local guards, and whoever runs git can skip them, as with any git hook:

| switch | config mode | shim mode |
|---|---|---|
| `git commit --no-verify` | skips the pre-commit and commit-msg entries | skips those shims |
| `git -c hook.moxi-repo-<event>.enabled=false ...` | skips repo's entry for that event | no effect |
| `git -c core.hooksPath=<other dir> ...` | repo's entries still run; the existing git hook is skipped | skips the shims and the existing git hook |

## Declaring a piece

A module declares a piece in the entry-point group `moxi.repo.git_hooks`, named
`<module>.<name>`, pointing at a table in a module that imports little:

```toml
[project.entry-points."moxi.repo.git_hooks"]
"notes.secret-gate" = "moxi_notes.gitpieces:SECRET_GATE"
```

```python
SECRET_GATE = {
    "event": "pre-commit",                    # one git event per piece
    "target": "moxi_notes.gates:pre_commit",  # the function the git hook calls
    "fail": "closed",                         # "closed" or "open"
    "order": 20,                              # 0-99, default 50
    "doc": "Refuse a commit that adds a secret.",
    "settings": {"refused-name": "multi"},    # optional: per-repo settings, "one" or "multi"
    "reasons": {"secret": "a staged file holds a secret"},  # optional: why it refuses
}
```

The piece's id is `<module>/<name>`. A setting's name is lower-case letters, digits and
`-`, starting with a letter, because git hands config names back lower-cased; it can't be
one of the registration's own keys (`event`, `target`, `fail`, `order`, `enabled`,
`recorded`). A reason's key has a setting name's shape too, and its sentence is one line
of at most 120 characters. repo refuses any other declaration and names the key.

The function takes a `moxi_repo.HookContext` and returns a `moxi_repo.Outcome`:

```python
import moxi_repo

def pre_commit(ctx: moxi_repo.HookContext) -> moxi_repo.Outcome:
    staged = ctx.git("diff", "--cached", "--name-only", "-z").stdout.split("\0")
    if any(name.endswith(".pem") for name in staged):
        return moxi_repo.Outcome.refuse("a key file is staged")
    return moxi_repo.Outcome.ok()
```

`HookContext` holds `event`; `root`, `git_dir` and `common_dir`; `args`, git's arguments;
`stdin`, the bytes git fed the git hook; `message_path` on commit-msg; `updates`, the
parsed ref lines, on pre-push; `settings`, this repo's settings for the piece, each name
to its list of values; `committer`, the spec's name when repo's committer is making the
commit, else None; and `git(*args)`, which runs git with the git hook's own environment, so
a partly staged commit is judged as it will land.

`Outcome` is one of `Outcome.ok()`; `Outcome.refuse(line, *more)` on pre-* and commit-msg
events; `Outcome.notice(line)` on post-* events, a failure the person committing should
see, printed at once; and `Outcome.record(line)` on post-* events, any other failure,
kept as a doctor record with nothing printed. A piece that raises has broken, and its fail
policy says what that does.

`Outcome.refuse` takes three optional keywords for the history, none of which is printed:

```python
return moxi_repo.Outcome.refuse(line, *more, reason="secret",
                                file="tests/fixtures/payment.json",
                                history_line="tests/fixtures/payment.json adds a token (stripe-key)")
```

- `reason` is the key of one of the piece's declared `reasons`; any other is dropped.
- `file` is the one file the refusal is about, relative to the work tree's top. Give none
  when the refusal is about several files, or when the file's name itself is the problem.
- `history_line` is one line you vouch for. Hand one over only when it holds nothing of a
  file's content and no secret: a word of the commit message it quotes may stand there, a
  secret's match never. When a refusal has several problems, give the first one's reason
  and line, and end the line with `, and 3 more`.

A piece that hands over none of them still has its refusal kept, with its id, event and
time.

A piece may change files and the index as any git hook may: what a pre-commit piece stages
lands in the commit. On a commit repo's committer makes (`ctx.committer` is set), a piece
that would change the index refuses instead and names the files, since that commit holds
only what its prepare step judged.

## The commit-rules piece

`repo/commit-rules` runs on commit-msg, fail closed, order 10. It checks:

- **Trailer shape.** The piece reads trailers as git's own parser does. The message's last
  paragraph is its trailer block when git reads it as one: every line a trailer
  (`Key: value`), or at least a quarter of them with a `Signed-off-by:`, a cherry-pick line
  or a key set in the repo's `trailer.*` config among them. A last paragraph git won't read
  that way is refused when it holds a trailer whose key is plainly one (hyphenated, on the
  refused list, or set in `trailer.*` config), since git then reads none of its trailers:
  put a blank line before them. Otherwise it is prose, so `Note: check length first.` at
  the end of a body passes. A line whose `:` is followed by `//`, a URL, is never a
  trailer. A line outside the block whose key is one of the block's keys, or a refused
  key, is a trailer stranded in the body. Every trailer has a value. A key on the repo's
  refused list is refused.
- **No tags.** The subject and body, without the block's trailers, comment lines and
  anything below the scissors line, are matched against the repo's tag patterns; with
  `tag-check-trailers` on, the block's trailers are matched too. With no pattern there is
  no tag check. A comment line is any line that starts with the repo's
  comment prefix, whatever git's cleanup mode: a line that starts with `#` is not checked
  even under `git commit -m` or `--cleanup=verbatim`, where git keeps it in the message, and
  with `core.commentChar=auto` the prefix is taken as `#`.

```text
repo: commit-msg refused by repo/commit-rules: no tags: line 3 has "TAG-12"; say it in plain words
```

Its settings live in each repo's git config, and only a command that names the repo
changes them. The first three take any number of values:

- `refused-trailer`: a trailer key the repo refuses, matched ignoring case.
- `tag-pattern`: a regular expression a tag matches.
- `rule`: one of the repo's own rules for a committer, free text. The piece checks none
  of them; `moxi repo rules` prints them.
- `tag-check-trailers`: one value, `true` or `false` as git spells a bool (`yes`, `on`,
  `1`, `no`, `off`, `0`). When true, the tag patterns are matched against every line of
  the trailer block as well, continuation lines included, so a trailer such as
  `Note: see TAG-12` is refused. Unset, it is false and the trailers are not read for
  tags. `add` refuses any other value; one written into git config by hand reads as true
  and refuses every commit, naming the fix.

```sh
moxi repo git-hooks add ~/src/app repo/commit-rules \
    --set refused-trailer=Signed-off-by --set 'tag-pattern=\bTAG-[0-9]+\b' \
    --set 'rule=say what changed and why in plain words'
moxi repo git-hooks add ~/src/app repo/commit-rules --set tag-pattern=   # no tag check
moxi repo git-hooks add ~/src/app repo/commit-rules --set tag-check-trailers=true
```

Two config keys turn it on more widely:

- `commit_rules.everywhere` (default false): `git-hooks add` and `refresh` register the
  piece in each repo they touch that lacks it. They touch only repos you name or that are
  in repo's index. To keep it off one of those, `disable` it there; a disabled piece is
  registered, so it is left alone.
- `commit_rules.tag_patterns` (default empty): the tag patterns a repo starts with when the
  piece is first registered there and no `--set tag-pattern` is given. It is read only
  then; a later change reaches no repo that already has the piece.

The refused-trailer list has no config default: refusing a trailer is decided per repo. A
pattern that won't compile, or that matches the empty string (it would find an empty match
on every line and check nothing), is refused by `add` before anything is written, and by
`moxi config` in the config file.

A check that judges commits after they were made, such as a push guard reading the commits
it sends, applies the same rules with `moxi_repo.commit_rules_problems(root, text)`: the
problems the piece would print for message `text`, read with the piece's settings and the
trailer config of the repo at `root`, and none where the piece is not registered or is
disabled. Every line of `text` is judged, comment-prefixed lines and lines below a
scissors line included, since a made commit keeps whatever git's cleanup left.

In the git hooks' history a refusal keeps the reason of its first problem (`tag`,
`trailer-shape`, `refused-trailer` or `setting`) and that problem's line, which quotes at
most the text a tag pattern matched or a trailer's key, never a trailer's value or a whole
line of the message.

## The command `moxi repo rules`

`moxi repo rules [PATH]` prints what a committer must know before committing in the repo
at PATH, or in the one you are in. It reads the two pieces above from the repo's git
config and always exits 0 on a repo:

```text
commit rules for /home/you/src/app
- trailers this repo refuses: Round, Reconciles
- no text matching: \bTAG-[0-9]+\b
- say what changed and why in plain words
Commit-Check: 3fa1c2d4e5b6
```

- The heading names the work tree PATH is in, a linked work tree's own top.
- Where `repo/commit-rules` is registered: the trailer keys it refuses on one line, a line
  for each tag pattern (`- no text matching, trailers included:` where
  `tag-check-trailers` is on), then each `rule` value as written. A kind with no value prints no
  line. Where the piece is disabled its lines still print, under one line saying so:
  `repo/commit-rules is disabled in this repo: nothing checks a commit against the lines
  below`.
- Where `repo/commit-proof` is registered, disabled or not: last, the `Commit-Check` line
  for what is staged in that work tree now. When the index has unresolved conflicts, or
  the piece has no salt there, a line starting `no Commit-Check line:` says why instead.
- With neither piece registered: `no commit rules for PATH`.

The pieces and their settings are the repo's, shared by all its work trees. The
`Commit-Check` line is not: each work tree has its own index, so run the command in the
work tree you commit in. Printing the line runs `git write-tree`, which writes the tree
objects of what is staged into the repo.

## The commit-proof piece

`repo/commit-proof` runs on commit-msg, fail closed, order 20, after the commit-rules
piece. It refuses a commit unless its message holds the `Commit-Check` line
`moxi repo rules` printed for the tree being committed. A committer therefore stages,
runs the command, reads the rules above the line, and commits with the line:

```sh
git add notes/today.md
moxi repo rules                      # prints the rules, then Commit-Check: 3fa1c2d4e5b6
git commit -m 'notes: add today' -m 'Commit-Check: 3fa1c2d4e5b6'
```

- **The line** is `Commit-Check: <h>`: the first 12 hex characters of SHA-256 over
  `commit-check`, NUL, the repo's salt, NUL, and the tree id `git write-tree` gives for
  the index. It shows the command ran on this staged tree. It is not a security boundary:
  whoever can read the repo's git config can make it.
- **The salt** is the piece's one setting, `salt`: 16 random hex characters written into
  the repo's git config when the piece is first registered there, and kept from then on,
  so a line copied from another repo doesn't match. Removing the piece and adding it again
  gives the repo a new one. `--set salt=VALUE` takes 16 hex characters and nothing else;
  `--set salt=` is refused, since the piece refuses every commit without one.
- **Where it is read**: every trailer paragraph after the subject's, a paragraph whose
  every line is a trailer (`Key: value`) or continues one, so the line may sit beside
  other trailers or in a paragraph of its own. The key is matched ignoring case. A
  paragraph with a prose line is prose and is left alone: a body may quote a line.
- **What passes without a line**: a commit repo's committer makes; a replay, which is a
  commit made while a rebase, cherry-pick or revert is in progress; and a clean merge,
  one other head merged and the index holding exactly the tree git makes of the two heads
  with no conflict (`git merge-tree --write-tree`, which git has from 2.38, under the
  2.39 repo needs anyway). A merge with a resolved conflict, or
  with a change added by hand, holds changes of its own and needs the line.
- During a replay, a resolved commit may carry the line for its newly staged tree. The
  piece reads and drops a matching line; a missing or wrong line still passes as replay.
- **What is refused**: no line, more than one, a line that isn't 12 hex characters, and
  a line that doesn't match the tree being committed. Each refusal names the command and
  the work tree to run it in:

```text
repo: commit-msg refused by repo/commit-proof: commit proof: line 3 doesn't match the tree being committed in /home/you/src/app: the index changed after the line was printed, or the line is another repo's; stage first, run: moxi repo rules /home/you/src/app, and commit with the line it prints
```

- **The line once read** is dropped: a message the piece passes loses the `Commit-Check`
  lines it read, with any line continuing one, and the commit is made without them. On a
  clean merge only the lines holding that merge's own value go. A refused message is
  left as it was written, and so is a commit repo's committer makes.

The piece checks the tree that will land. Under `git commit PATH` and `git commit -a` git
commits a temporary index, so the line for the work tree's whole index doesn't match when
those commit something else: `git commit -a` over unstaged changes is refused as stale,
and so is a commit whose pre-commit hook staged more files. Stage first, run the command,
then commit with plain `git commit`; after a hook restages, run the command again.

The `repo/commit-proof-replay` companion keeps proof when amend or rebase preserves a
commit's change. The `repo/commit-proof-record` companion records a pending line or
committer pass after Git makes the commit. They store the local record in the repo's
common git folder, shared by linked work trees. Adding `repo/commit-proof` also adds both
companions and starts the record.

`moxi repo proof RANGE [PATH]` reads that local record and reports each commit as proved
or unproved. It recognizes preserved changes, clean merges, cherry-picks and reverts, and
prints amend or interactive-rebase commands for commits that need proof.

A commit accepted by its line or by repo's committer is written to the local record in
the repo's git folder after git makes it; the commit message does not keep the line. The
record is local to this clone, so the same commit on another machine reads unproved there.
If an older registration lacks either support piece, run `moxi repo git-hooks add PATH
repo/commit-proof` again to add them and start the record.

A replay proves the committed change, not its message, so it does not rerun message
checks. A change moved elsewhere in the same file can still read `replay` because proof
compares patches without context lines. A line pass can also remain pending when a later
commit-msg hook refuses; a later `--no-verify` commit of the same tree and parent can take
that stale pass. The proof output says `replay`, never `line`, when only the change is
known.

One config key turns it on more widely: `commit_proof.everywhere` (default false) makes
`git-hooks add` and `refresh` register the piece in each repo they touch that lacks it,
as `commit_rules.everywhere` does for the commit-rules piece. To keep it off one of those
repos, `disable` it there.

In the git hooks' history a refusal keeps its reason (`no-line`, `several`, `malformed`,
`stale`, `no-tree`, `no-salt` or `unwritten`) and no line.

## The committer

```python
import moxi_repo

spec = moxi_repo.Spec(
    name="notes/snapshot",               # <module>/<name>
    root="/home/you/notes",              # the work tree's top
    paths=("notes",),                    # what it commits, read literally; "." is all
    author=("notes-bot", "bot@example.invalid"),
    min_interval_s=300,                  # seconds since this author's last commit
    push="origin",                       # None: no push
    doc="commits your notes on its own", # one line for the git hooks page, or None
    timer="notes/snapshot",              # the timer that runs it, <module>/<name>, or None
)
result = moxi_repo.commit(spec)          # one pass; never raises
print(result.line())
```

A pass takes the committer's lock in the repo's common git dir (try once by default; pass
`wait_s=` to wait). It commits only the paths the spec names, leaves a path someone else
staged for a later pass, and leaves out a file over `max_bytes`. A prepare step,
`prepare(ctx) -> Prepared(drop=[(path, reason)], refuse=None)`, may drop paths or refuse
the pass. The default message is `<spec name>: N paths`, with no text taken from file
names or content; `message` and `trailers` callables can give your own. Every path
reaches git in its literal form, and lists of changed paths go on stdin, never in argv.

When a tracked folder has been replaced by a link (or, on Windows, a junction), `git add`
refuses the paths that were under it. A pass takes those tracked paths out of its index
instead, so the commit holds them as removed (earlier commits keep their content), and
names each, `removed from the index: its folder notes/x is now a link`; the link itself is
committed as any new path. Nothing on disk is touched, and nothing is read through the
link. A folder that is merely missing, or that can't be read, is not taken for a link. The
spec's state keeps the folder, with the first few paths and their count, and the doctor
shows it at once, as long as the folder is still a link: make it a folder again with its
files and the next pass commits them back and the row goes, or remove the link. When the
prepare step drops an added file, these removals are held back with every other deletion,
and the link with them.

A pass stages its paths in batches of at most 1000 paths and 64 MiB, each `git add`
under its own 30 s limit, and stages at most 10,000 paths, starting no batch after two
minutes; the rest waits for the next pass, and the result's line says how many. A batch
that runs out of time is left out, each of its paths named, and the others are committed.
A batch git refuses is tried again once the pass has read the work tree again (a file
deleted meanwhile is simply gone), and then cut in halves until the paths git refuses are
found and named. When no batch could be staged, the pass ends `error`.

A pass never stages in the work tree's index. It reads `HEAD` once, stages in an index of
its own built from that commit, and the prepare step's `ctx.git` reads that index, so it
sees the pass's staging and no one else's. The committer runs the hooks `git commit` runs
itself, with `git hook run`: pre-commit, prepare-commit-msg and commit-msg on its own
index, post-commit after the commit lands. A path a hook takes back out of that index is
left out as "dropped by a git hook" and named in the commit record. The commit lands only
if the branch still holds the commit the pass started from; when another git committed in
the meantime, the pass starts again once from the new `HEAD`. Afterwards the work tree's
index is caught up with the commit under git's own index lock, leaving anything someone
else staged. When that lock stays held for 30 s, the pass still ends `committed`, its line
says "the index of N committed paths is owed", and a doctor record opens; every later pass
of any spec on the repo, in whichever of its work trees it runs, catches up the index of
the work tree the commit landed from first, and commits nothing until it can. A work
tree moved since (`git worktree move`, or the whole repo moved) is found where it now
stands; a debt is dropped unpaid only once its work tree is removed.

`result.status` is one of `committed`, `clean`, `throttled`, `busy` (another pass holds
the lock), `index-busy`, `refused` (a git hook or the prepare step refused) or `error`.
`index-busy` says its cause in the detail: git's index lock held before landing, or while
an owed index waits to be caught up (those two count toward the stale-lock record after
five passes in a row), the branch's ref lock held while a pass settles what is owed, or
another git committing during the pass twice. The push part runs on every pass that holds
the lock: it pushes when the branch is ahead, and retries a failed push after
`push_backoff_s` seconds. A branch too far ahead to push in one go (the push runs out of
time, or the connection drops, while the remote still answers `git ls-remote`) goes up in
pieces: fast-forward pushes of older commits on its first-parent line, one piece per pass,
half as many commits after each piece too big and twice as many after one that went up in
under a minute. A single commit too big for 120 s gets twice the time on each try, up to
32 minutes. Resizing a piece shows as the doctor's warn row and opens no record; a remote
that doesn't answer, a refusal, and a single commit that ran out of 32 minutes open the
push record. That last record gives the command to push the branch once by hand, which
has no time limit and runs the same hooks. A branch still going up in pieces is pushed even after you switch away from
it. `result.pushed` names only the branches a pass left level with their remote;
`result.pushed_part` holds `(branch, sent, left)` for a piece short of the tip, also in
the result's line and in `moxi repo commit --json`. A push a pre-push hook refused reads
as the hook's refusal, with its own lines, and one the push's time limit cut short while
the hook ran says so. When git gives no answer to the read of the repo's `core.sshCommand`
before the push, no push is started: the failure says that, keeps the piece's size and
opens the push record.

`moxi_repo.save_spec(spec)` saves a spec whose callables are `"pkg.mod:fn"` strings into
the repo's git config, and `moxi_repo.commit_saved(root, name)` runs it. A saved spec's
`message` is kept as the summary line itself, not a target: `message="pkg.mod:fn"` makes
that text the commit's subject, and a callable `message` can't be saved.

- `moxi repo commit PATH [--spec NAME] [--wait-s SECONDS] [--json]` runs one saved spec, or
  every spec saved in that repo, and prints each pass's line. It exits 1 on an error or a
  failed push, 3 when a pass was refused, 75 when `--wait-s` ran out on a busy lock, else 0.
- `moxi repo specs [PATH] [--json]` lists saved specs, and specs that ran without being
  saved, each with its last result. Its JSON also gives a saved spec's last commit (its
  author's newest), each branch's last pushed commit and when the committer pushed it
  (`pushed_at`), and for each branch whose push is failing, the last failure and `since`,
  when the failures in a row began. One `since` is kept per failing branch and dropped
  once a push goes out.
- `moxi repo specs remove PATH NAME` forgets a spec: its saved section, its state and its
  doctor records.

A failure the committer can't show its caller, such as a refused pass run from a timer, is
kept as a doctor record, replaced on each pass and cleared once the condition ends.

### Words a spec's module gives the page

A saved spec's `doc` and `timer` are what its module said when it last saved the spec. A
module whose words can change with its config answers for its spec at every read of the
git hooks page, in the entry-point group `moxi.repo.specs`, named `<module>.<name>` for
the spec `<module>/<name>`:

```toml
[project.entry-points."moxi.repo.specs"]
"notes.snapshot" = "moxi_notes.spec:words"
```

The target is called as `words(root, name)` and returns `{"doc": ..., "timer": ...}`
(each a string or None) or None when that root and name aren't its spec now; the page
shows what it returns. The entry may come from any installed distribution, so a spec's
words follow whichever module answers for it. A target that can't be loaded or that
raises, two declarations of one spec, or an answer of another shape gives the page no
line and no timer, and the page still loads; repo logs the failure once. A spec no module
declares shows its saved words while the module its name begins with is installed, and
none once that module is gone.

repo also exports the small git helper the committer uses:
`moxi_repo.git(root, *args, timeout_s=30)` runs git with no prompts and git's local and
pathspec variables removed, `moxi_repo.changes(root, staged=True)` returns the staged (or
`rev_range=(a, b)`) changes as `Change(status, path, old_path, blob)`, and
`moxi_repo.literal_pathspec(path)` gives a path's literal pathspec form.

## Projects

repo keys every repo by its path. With the projects module installed
(`moxi install projects`), these work too:

- an argument that isn't an existing path, has no path separator in it (`/`, and `\` on
  Windows) and doesn't start with `~`, is a project key (matched ignoring case) wherever a
  command takes PATH. An unknown key exits 2;
  a projects store that can't be read exits with projects' reason and fix;
- `git-hooks list` and `specs` show each repo's project key;
- `git-hooks list --projects` adds every project's repo, including those repo hasn't
  touched, shown as not indexed.

A projects error leaves the key column empty with one line; a listing never fails because
of it. Without projects, paths work as before. The git hooks never ask projects anything.

Another module resolves its own PATH arguments the same way with
`moxi_repo.api.resolve_project(arg)`, which raises `moxi_repo.api.ProjectUnavailable`
with the exit code in `code`.

## Doctor checks, upgrades and uninstall

### What `moxi doctor` shows

`moxi doctor repo` adds these rows. They only read: nothing is written or cleared.

- **git**: the git on `PATH` against 2.39, and the mode a repo that isn't pinned gets. On
  macOS also `/usr/bin/git`: when it is below 2.54 and a repo uses config mode, a commit
  it makes runs no piece there, and the row says to pin that repo to shim mode
  (`moxi repo git-hooks add PATH --mode shim`).
- **The index** (`index`): a `fail` row when repo's index of repos can't be read. Nothing
  overwrites it then, and the verbs that need it refuse, since it is the one list of the
  repos repo has written to; fix or remove the file named, then index each repo again with
  `moxi repo git-hooks add PATH`.
- **Each indexed repo** (`hooks PATH`): every event's hook entry, shim or launcher is
  there and is repo's; the interpreter and runner it names exist (a `fail` row when one is
  missing; a `warn` row when it names another environment's); a shim another tool moved
  aside (`<event>.legacy`, which that tool runs, is fine, and its interpreter and runner
  are checked as a shim's are; any other name means the pieces don't run); a chain line still needed, with the line to add; a launcher missing where
  the chain line is in place, which makes the pieces skip quietly; a registered piece that
  no installed module declares (a `fail` row when it is enabled and closed, since it then
  refuses every commit). With nothing wrong, one `ok` row gives the mode and each event's
  pieces. Most fixes are `moxi repo git-hooks refresh PATH`.
- **Each spec** (`spec PATH NAME`): changed paths that have waited more than an hour past
  the spec's interval; commits not pushed to its remote, with the last push error; paths
  left out for over an hour, with why and since when (a path someone else staged that no
  commit takes, a file over `max_bytes`); and a push record no pass will clear by itself,
  for a spec that isn't saved or a branch no pass pushes any more.
- **Uncovered files** (`uncovered PATH`): in a repo with a saved spec, changed or
  untracked files, not ignored, that no saved spec's paths cover. Up to ten are named,
  with the count.
- **The ledger** (`ledger KEY`): a `warn` row for each open doctor record whose subject is
  gone (its repo, piece, spec or branch), or whose piece lacks its `recorded` flag. The
  next `refresh`, `git-hooks` or `specs` verb on that repo, or the repo's next committer
  pass, takes care of it: it clears a record whose subject is gone, and sets a missing
  `recorded` flag.
- **Projects** (`projects`): `ok` when a project key works in place of PATH; `off`, with
  the fix `moxi install projects`, when projects isn't installed, is broken, or doesn't
  offer the interface repo reads.

The core shows the records repo leaves as `fail` rows of their own (`record KEY`): a piece
that broke or returned `record`, a refused or failed commit pass, a failed push. Each goes
when its condition ends; `moxi doctor --clear repo KEY` removes one by hand.

### Upgrades

Running `moxi install repo` again is how you upgrade repo, and each run runs repo's
setup: `refresh` over every indexed repo, so an install that moved the
environment rewrites every hook entry, shim and launcher to name the new interpreter. The
doctor flags repo when its setup last ran at another version, with `moxi install repo
--setup-only` as the fix: it runs repo's setup again without installing anything. One repo's problem, such as a repo that no longer exists, is printed with its
fix and stays as a doctor row; the install still finishes. The setup fails only when it
can't run at all: no git 2.39 or later while repos are indexed, or repo's config or its
index can't be read.

`refresh` stays for what an install doesn't see: a git upgrade or downgrade, or a change
of `git_hooks.mode`.

### Other modules' upgrades, and uninstall

repo listens to every module's install and uninstall (through the core's `moxi.installs`
group), so a module's pieces in your repos follow the module:

- **A module installed or upgraded.** Last in each `moxi install <module>`, repo reads that
  module's declarations again and, in every indexed repo, rewrites each of its pieces whose
  event, function, fail policy or order changed, with one line per piece. Only those four
  keys are rewritten: whether the piece is enabled, its `--set` settings and an open doctor
  record stay as they were. A piece the module no longer declares is removed, as `remove
  PATH PIECE` removes it, with a line naming it and the repo. So an upgrade that moves a
  piece's function doesn't leave a closed piece refusing every commit.
- **A module uninstalled.** `moxi uninstall <module>` removes that module's pieces from
  every indexed repo, and forgets its committer specs there, saved or not, with their
  state and doctor records, as `moxi repo specs remove` does. repo notes when the module
  was uninstalled (one time per module, forgotten when it is installed again), so a piece
  it couldn't take out, because another process held that repo's lock, says when its
  module went.

A repo that can't be read (a broken git config, say) is named with the reason and left as
it is; the other repos go on. A piece whose new declaration is refused is left as it was,
with a line.

**`moxi uninstall repo`** first takes out of every indexed repo everything repo wrote
there, as `moxi repo git-hooks remove PATH` does: its git config sections, hook entries
and shims, each existing git hook it moved to `<event>.local` moved back, the launcher, and
`<git dir>/moxi-repo/`, the git hooks' history with it. It names each git hook file that still holds a chain line, which
does nothing once the launcher is gone, for you to delete. A git hook it moved aside whose
place another tool's hook has taken stays where it is, named, for you to merge or delete.
An indexed path that is no longer a repo is dropped from the index with one line; when
its git dir is still there with no work tree (a bare repo whose last worktree was
removed), what repo wrote in that git dir goes too, and the line says what went. When
that git dir's `core.hooksPath` points outside it, repo removes only its own shims there,
says so, and names each chain line and each git hook it moved aside that it leaves there.
Then every doctor record repo left is cleared.

It reads every indexed repo before it removes anything. If one can't be read (a broken
git config, say), it removes nothing and the uninstall stops with the reason, before
repo's package is removed; fix it and run the uninstall again. If a step still fails once
removing began, it stops there: that repo and the rest stay indexed with their records,
and the last line names the repos already cleaned. With `--purge` the uninstall also asks
whether to remove repo's index and its ledger of records; the history is not in that
folder, so it adds nothing there. `moxi repo git-hooks remove PATH` takes the history too;
removing one piece, or uninstalling the module it came from, keeps what it did. The history
of a repo that isn't in repo's index stays: delete its `<common git dir>/moxi-repo/` folder
yourself.

## The git hooks page

With the `ui` extra, the browser UI shell shows a git hooks page, drawn with the shell's
ui kit. Its header names it, `Git hooks`, with a line that says every repo runs its
hooks when nothing needs saying, else how many repos and pieces, and when it was read;
`Add a repo` stands at its right where the page offers its acts. Then three parts. One
box says in one line whether every repo runs its hooks, and lists what needs you: a
piece with no module left, a hook entry gone, an auto-commit that keeps failing, a chain
line to add, an open record. Each says where, and how to fix it, with the command to copy
where a command fixes it. `Repos` is one table with a row per repo, by its project's name
with the projects module installed and by its folder without it: its pieces, its state
(what needs you, in heavier words), its latest news and its act. A project whose repo has
no hooks is a row under `No hooks`, with Add; past five, a line says how many more. A
row's chevron or its line opens it in place: each git event with its pieces in the order
they run, today's records, the auto-commit's last pass, commit and pushes, the repo's
rules, git's version and mode, and its commands. On a phone a row is a card. `Pieces`
lists every piece the installed modules offer, where each is in use, and what happens
when one breaks. The page gets hook and spec facts from the same reads as
`moxi repo git-hooks list --json` and `moxi repo specs --json`. Its times follow the core time zone
and clock settings (`moxi config moxi`), as do the times `moxi repo specs`, the doctor's
rows and the committer's records show; `--json` keeps epoch seconds.

`Latest` lists today's refusals and breaks. An open doctor record carries its
matching history under `Today`, with `Show` for the record's text. Open `30 days`
to see earlier days. When a UTC history file filled up, a day it touches shows
counts as lower bounds and says when the file filled. `Turn off` includes all
of the piece's refusals today, including refusals carried by an open record.

An auto-commit says whether it still pushes: a push that keeps failing is an item timed
`since` the first failure in the row, with `last pushed <time>`, and the repo's row ends
its news with `last pushed <time>` until everything is pushed again. Opened, an
auto-commit whose module gives it a line says it first (`notes/snapshot · commits and
pushes your notes on its own`), with a `Services` button to the timer that runs it when
the module names one and services is installed. A module that answers for its spec gives
the line and timer at every page read (see [Words a spec's module gives the
page](#words-a-specs-module-gives-the-page)), so notes switching both snapshot triggers off
removes them at the next read, without waiting for another snapshot pass. A piece left by
a module that was
uninstalled says `<module> was uninstalled at <time> and left its piece`, timed `since`
then.

The page can do three things itself: add pieces to a repo (or add the repo alone to the
list), turn a registered piece on, and refresh a repo, each only where it would change
something. Each first reads what it would write, the same plan `moxi repo git-hooks
add`, `enable` and `refresh` make, and draws every key, hook file and index entry of it,
with the old value of any key it puts back. What you press sends that plan's digest, and
the verb writes only if the plan it makes again, under the repo's lock, has the same one;
otherwise it writes nothing and shows the new plan. A press sent twice writes nothing the second time. Before writing, the page
checks with ui that it would write where your terminal does, as every page that writes
does. The page doesn't disable, remove or change a setting; those are commands to copy
and run in a terminal.

Who can press them: anyone holding the page server's token, as with every page act. Any
process running as you can already run `moxi repo git-hooks add`, so the page reaches no
repo that process couldn't.

In a copy of Moxi (one whose environment sets `MOXI_ANCHOR_HOME`, such as a preview), the
page changes no repo outside the copy's folder: a repo whose work tree, git folder or hooks
folder lies outside it is refused, and the page only reads it. A `moxi repo` command typed
in the copy's terminal acts as typed.

**On the Projects page.** With projects' page in the shell too, repo places a
`project-facts` component on the Projects page. A project whose repo has a broken git
hook says so on its closed row, heavy: `a git hook broke at <time>`, at the newest
breakage's time. Broken means a failing check of the repo, a piece whose run broke, a push
that failed, or an auto-commit pass that ended in an error. A refusal is not breakage: a
piece or hook that refused a commit did its job. An opened project gets a `Git hooks`
row. For each repo it says what broke first, then what else needs saying (a refused
auto-commit, a warning), then the repo's pieces in run order by this page's names, with
`<piece> is switched off here` for each one switched off. With two or more repos each
line starts with the repo's folder, and past six lines the sixth ends `<n> more`. The
row's `Git hooks` link opens this page at `project/<key>`, with the project's first repo
open. The component reads only `/api/repos`, when it is placed, every 60 seconds while
the tab is visible, and once when the tab is shown again. A read that fails, or an answer
that isn't `up`, leaves out everything of repo's until the next good read.

## Install

Linux, Python 3.12 or later, git 2.39 or later, and [uv](https://docs.astral.sh/uv/).
Pushing needs a remote you can already push to without a prompt.

repo also has macOS and Windows code. On macOS it takes the Xcode command line tools' git
or Homebrew's; on Windows, Git for Windows. The repository's CI runs repo's tests on both
without gating, but nobody runs repo there yet, and the Windows path, where git runs the
hook entries and shims through Git for Windows, has never been run on a real machine:
treat macOS and Windows as untested.

```sh
uv tool install moxi
moxi install repo
```

The first line installs `moxi`, Moxi's core, which provides the `moxi` command; the
second adds repo beside it and runs repo's setup. The repository's README, at
[CodeManEthan/moxi](https://github.com/CodeManEthan/moxi), covers the `moxi` command and
lists the other modules.

## Dependencies

`moxi`, Moxi's core. The projects module is optional and reached only when installed.
The `ui` extra (`moxi-ui`, the browser UI shell)
adds the git hooks page; see [The git hooks page](#the-git-hooks-page).

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-repo-v0.1.4/packages/repo/LICENSE).
