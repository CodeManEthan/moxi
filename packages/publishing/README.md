# moxi-publishing

Moxi's publishing module keeps private text out of a public git repo. You mark a repo
public, and three git hook pieces, run by Moxi's repo module, guard what it commits and
pushes. The pattern sets they read (credentials, and your private names) are Moxi's secrets
module's. A repo that isn't public can keep the same clean history without being called
public ([Clean history](#clean-history)).

```sh
moxi publishing enable ~/src/app --github alice/app
moxi publishing list
moxi publishing scan ~/src/app
moxi publishing disable ~/src/app
```

## The public flag

`enable` registers the pieces `publishing/message` (commit-msg), `publishing/content`
(pre-commit) and `publishing/push` (pre-push), then writes `moxi-publishing.public = true`
into the repo's own git config. A public repo always keeps a [clean
history](#clean-history), so `enable` turns that on too: the clean flag, and the trailer
keys commit-rules refuses. Each piece reads its flag first: a piece registered in a repo
without it refuses, since whoever registered it meant the repo to be guarded.

A refusal of these three pieces, or of [push approval](#push-approval)'s, is kept in
repo's git hooks' history with the key of the reason it names (`credential`, `rewrite`,
`no-word` and the like), and nothing else of it: no file, no line, no word of a message,
no name of a file, branch or remote, never a credential or a private name.

`disable` removes the push piece, then the public flag. Where `enable` turned clean
history on, or the repo was enabled before clean history existed, `disable` turns it off
too; a repo that kept a clean history before it was made public keeps it, and `disable`
names `clean-history disable` for it.

`list` shows every repo that keeps a clean history, has push approval, is marked public
or is [left out of project add](#leaving-a-repo-out): a line with its choices (`public:
yes; clean history: yes; push approval: main`, then `; project add: left out` where it
is), then each piece's state and settings. `--json` gives them as `public`, `clean`,
`approval` (the branch patterns, or null) and `left_out`.

`enable` warns when secrets' private names list is empty: add yours with
`moxi config secrets`.

## Clean history

A repo can keep its history publishable without being public: clean commit messages and
no private text, so it could go public later, or be read by someone it is shared with.

```sh
moxi publishing clean-history enable ~/src/app
moxi publishing clean-history disable ~/src/app
```

`clean-history enable` registers the message and content pieces (their settings seeded
as `enable` seeds them), makes sure repo's commit-rules piece, `repo/commit-rules`,
refuses each trailer key in publishing's `defaults.refused_trailers` (`Round` and
`Reconciles`, the trailers Moxi's rounds writes for its own records), and writes
`moxi-publishing.clean = true` into the repo's git config. A repo that already has
commit-rules keeps its settings: the keys it doesn't refuse yet are added to its
`refused-trailer` list, never replacing it.

The message and content pieces then run as in a public repo: `Claude-Session` is dropped
from every message, and a message or an added line holding a credential, a private name or
a provenance pointer is refused. The push piece is not registered; nothing about pushing
changes.

`clean-history disable` removes the two pieces and the flag, and takes back out of
`refused-trailer` only the keys `enable` added (recorded in
`moxi-publishing.clean-trailers`). It removes commit-rules only when `enable` registered it
and nothing else is set there. It refuses in a public repo, which always keeps clean
history: run `moxi publishing disable` first.

`moxi publishing enable` turns clean history on as part of marking a repo public.

## Push approval

A repo can ask for your approval before an agent pushes some of its branches. It is a
choice of its own, apart from clean history and from being public.

```sh
moxi publishing approval enable ~/src/app --branch main --branch 'release/*'
moxi publishing approval disable ~/src/app
```

`approval enable` registers the pre-push piece `publishing/approval` with its `branch`
setting holding the patterns, replacing those it had. A pattern is a branch name (`main`,
not `refs/heads/main`) in which `*`, `?` and `[...]` are wildcards; `*` alone is every
branch. The piece reads no public or clean flag and assumes no branch names or CI: it
guards exactly the branches its patterns name.

When a push runs inside an agent's session (Moxi's agent test: a harness's program above
the push, or the harness's mark in its environment), each ref line that creates, moves or
deletes a named branch needs `MOXI_PUBLISHING_PUSH_WORD`, set to where the push was
approved and matching `push.word_pattern` in full. Tags need it too: an agent's push that
creates, moves or deletes any `refs/tags/` ref needs the word wherever approval is on,
whatever the patterns name, so a release tag pushed by an agent needs your word even
where the patterns name only `main`. A push from your own terminal, or from a Moxi unit
such as notes' snapshot, needs no word.

A push that passes is logged in the push log, `pushes.jsonl` in publishing's state
directory, with the word or null and the harness the agent test named or null. Where the
push piece runs too, its own record logs the push, word included.

The message and content pieces run where the repo is marked clean or public; a public
repo counts as clean, so a repo enabled before clean history existed needs nothing.
Registered in a repo marked neither, they refuse every commit, naming both commands.

## At project add

Where projects is installed, `moxi projects add` asks two questions for a new project
whose root is in a git repo, or whose `--create` makes one:

- "Keep this repo's history publishable (clean commit messages, no private text)?",
  suggested yes. Yes runs `moxi publishing clean-history enable` on the repo.
- "Ask for approval before agents push to some branches?", suggested no. Yes asks which
  branches (patterns, separated by spaces), with no suggestion; the patterns named go to
  `moxi publishing approval enable`, and an empty answer turns nothing on.

The add asks only with a terminal on both stdin and stdout. Run from a script or an
agent's shell, it turns nothing on and prints each question with the command that sets it
later. The Projects page's Add panel shows the same questions as fields.

Three settings answer for the machine, so the add asks nothing for that choice and
applies it, in a terminal or not:

| key | values | default |
|---|---|---|
| `project_add.clean_history` | `ask`, `yes`, `no` | `ask` |
| `project_add.push_approval` | `ask`, `yes`, `no` | `ask` |
| `project_add.approval_branches` | branch patterns | `[]` |

With `push_approval = "yes"` and no branches listed, a terminal add asks for them, and any
other add turns nothing on and says so. The questions read no repo's git config, so a repo
that already keeps a clean history is asked again; a yes then changes nothing.

### A repo projects makes public

publishing's link with projects also offers one act, `mark_public(project, github)`, for
a projects that makes a project a public GitHub repo. It does what `moxi publishing
enable PATH --github OWNER/REPO` does on the project's repo, by the same function, and
gives back the lines that command prints, a note or a warning among them, for projects
to show. It talks to no network and pushes nothing. In a repo
[left out of project add](#leaving-a-repo-out) it marks nothing, and its one line says
why and names the command. Where the project's root is in no git repo, or the mark can't
be set, it raises, and the repo stays as it was made. A projects that knows no such act
never calls it.

### Leaving a repo out

A repo you never want a project add to change, say one that holds many projects' notes,
can be left out:

```sh
moxi publishing project-add disable ~/src/shared
moxi publishing project-add enable ~/src/shared
```

`disable` writes `moxi-publishing.left-out = true` into the repo's git config. After
that, a project add whose root is in that repo turns neither clean history nor push
approval on there, whatever you answer and whatever the `project_add.*` settings preset,
and its output says so: `publishing: clean history left off: <repo> is left out of
project add (moxi-publishing.left-out); ...`, with the command that turns it on by hand.
The public mark projects asks for stays off there in the same way.
The questions are still put, since they read no git config. `enable` removes the mark.
Neither step turns clean history or push approval on or off, and `moxi publishing
clean-history enable` and `approval enable` still act on a left-out repo. `moxi publishing
list` and `moxi doctor publishing` show the mark for each repo repo has indexed.

## Settings

Each piece's settings live in the repo's git config, so the git hooks read nothing outside
the repo for them.

| piece | setting | values | what it is |
|---|---|---|---|
| message | `drop-trailer` | any number | Trailer keys removed at commit. |
| message | `pass-trailer` | any number | Trailer keys a later commit-msg git hook in this repo reads: left in place at commit. |
| push | `main` | one | The repo's main branch. |
| push | `protected` | any number | Branches beside `main` a push may never delete. |
| push | `word-required` | one | Retired: while it holds `true` every push is refused (see [The push piece](#the-push-piece)); `--set word-required=` removes it. |
| push | `free-ref` | any number | Ref patterns outside branches and release tags a push may create, move or delete. |
| push | `standing-branch` | any number | Patterns such as `ci/*` naming [standing branches](#standing-branches): pushed only at a local branch's tip. |

Where `enable` first registers a piece, the piece's settings start from publishing's
config: `defaults.drop_trailers` (`Claude-Session` and `Commit-Check`) and `defaults.main`
(`main`). Running `enable` again on a repo keeps the settings it has; a later change to a
default reaches no repo already enabled. `defaults.word_required` is retired: a config file
that still sets it is read as though it didn't.

`--set KEY=VALUE` sets one. Every `--set` for one key together give that key's whole
list, **replacing** its seed or what the repo had, so `--set drop-trailer=Claude-Session`
alone leaves `Commit-Check` off the list. `--set KEY=` alone removes the key.

A key on `pass-trailer` is never dropped, even when `drop-trailer` holds it too. Use it for
a trailer another commit-msg git hook reads after publishing's piece has run, such as a
check line your own hook verifies and removes:

```sh
moxi publishing enable ~/src/app --set pass-trailer=Commit-Check
```

`free-ref` takes full ref names in which `*`, `?` and `[...]` are wildcards, such as
`refs/notes/*` or `refs/tags/docs/*`. `enable` refuses a pattern that could match a branch
(`refs/heads/...`) or a release tag (`<package>-v<version>`).

`standing-branch` takes a fixed prefix of one or more path parts, each ending in `/`, then
`*`: `ci/*`, `ci-full/*`. `enable` refuses one that is anything else, or that matches
`main` or a `protected` branch, and writes nothing; it judges the three keys as they will
stand after the call, so `--set main=...` that a pattern already there would match is
refused too.

## The message piece

On every commit, merge and replay that runs commit-msg, the piece reads every line above
git's scissors line, comment lines included. It drops each trailer line on `drop-trailer`
(with the lines continuing its value), leaves each on `pass-trailer` as it is, and refuses
a line holding a hit of secrets' `credentials` or `private-names` set, or of a provenance
rule. A refusal names each line as `line N, <rule>: <text>`; a secrets hit is named by its
rule only, so a credential never prints.

git drops the lines below the scissors line only from a message you edit; `-m`, `-F` and a
tag's `--cleanup=verbatim` keep them. The hook can't tell which, so the push piece and
`scan` read a made commit's or tag's message whole, scissors line and all.

## The content piece

On every commit, the piece reads what the commit adds as git stores it, through repo's
shared reader of added material (`read_added`, repo's interface 3): every added line,
whatever `.gitattributes`, diff drivers, text conversion or colour config say, a moved
file whole (renames are off), and each new path's name. Each goes through secrets'
`credentials` and `private-names` sets and the provenance rules for files. A refusal names
`path:line: set/rule`; a provenance hit shows its line too, with any secrets hit on it
replaced by its rule, and a secrets hit alone never shows. A hit in a new path's name
prints the path with the hit replaced by its rule.

A merge is judged by its own lines only: a line counts when it is added against every
parent, and a path when no parent has it. Lines a merge brings in from its other parents
were judged when those commits were made, and are judged again when they are pushed.
git runs `pre-merge-commit`, not `pre-commit`, for a merge that needs no hand changes, so
the piece doesn't run there. Such a merge's lines all come from its parents unless a merge
driver (`merge=` in `.gitattributes`) writes new ones, and those are read at push.

Every tracked path is scanned. A hit someone has judged and kept goes in an allowlist,
read from the index, so an allowance counts only once it is staged:

- `.secrets-allow` at the repo's root: credentials lines in secrets' format.
- `.residue-allow` at the repo's root: `path TAB exact text TAB why`, letting that
  provenance text stand in that file (`@path` for a path name). The provenance rules skip
  this file itself, since it spells what it lets stand; the secrets sets still read it.
- `secrets-allow-private` in the repo's common git directory (whatever that directory is
  named, a bare clone's say): lines of every set, private names among them, where git
  never tracks them.

A malformed allowlist, a secrets set that can't run or a failed git read refuses the
commit, naming why.

## The push piece

Nothing leaves a public repo unless every ref the push moves follows these rules:

| what is pushed | allowed when |
|---|---|
| a branch created or moved | the remote's tip is an ancestor of the new one: a public branch is never rewritten |
| a branch deleted | it is not `main` or on `protected`, and the remote's tip, as this repo has it, is in the tracking ref of `main`; otherwise "fetch first" (for a push to a bare URL, which no fetch gives tracking refs: push through a named remote) |
| a tag shaped like a release tag (`<package>-v<version>`) | never moved or deleted; created only when it is a release tag of a member at its commit and passes the tag gate ([Releases](#releases)), read against the tracking ref of `main` |
| any other tag or ref | a `free-ref` pattern names it; then it is created, moved or deleted freely |

Every ref pushed points at a commit or a tag of one, and each ref name goes through
secrets' sets. A `free-ref` pattern never applies to a branch or a release tag, even one
written into git config by hand. GitHub's rulesets still hold on the server.

What a push makes public for the first time is scanned as a commit would have been; a
file already public is not read again. So when you add a name to secrets' private names
list, the next push also scans the whole tree, with no one asking: the piece keeps, for
each branch in the repo's git config (`moxi-publishing.<branch>.names-scanned`), a
fingerprint of the list that branch's last passing whole-tree scan used, which holds no
name. For each branch the push creates or moves whose record differs from the list, or
which has none yet, the push scans the whole tree at its new tip, as `moxi publishing
scan` does. The record is per branch because only the branches pushed are scanned: a
later push of another branch still scans its own tree. A hit refuses the push: the text is
already public in earlier commits, and the push is refused so a new tip doesn't publish
it again. Take it out in a new commit, or allow it (in the repo's allowlist, or for a
name in secrets' `private_names.allowed`), and push again. Once every tree passes, the
fingerprint is recorded for each branch scanned. A push that only deletes, or only
pushes tags, scans no whole tree; a branch it deletes has its record dropped. `moxi
publishing list` and `moxi doctor publishing` show a repo whose next push owes the full
scan; they read only the records of branches the repo still has, as its own branches or a
remote's as the last fetch or push left them, so the record of a branch deleted outside a
push (and pruned) keeps nothing owed. The scan runs only on your machine: CI's scan has
no private names.

### Pushing tags

A push creates at most one tag, of any kind: a release tag, or a tag a `free-ref`
pattern names. A push that creates two or more is refused whole, naming the count, so
push them one at a time:

```sh
git push origin proj-a-v0.1.0
git push origin proj-b-v0.3.1
```

Each tag then gets its own push event and its own release run, and no release waits on
another tag of the same push. (GitHub starts nothing at all for the tags of a push that
creates more than three.) Moving or deleting a `free-ref` tag, or pushing a branch beside
the one tag, is not counted.

Everything the push makes public for the first time is judged as a commit would have
been. Already public means reachable from a branch or tag that the address the push goes
to lists, asked at each push, or from a ref's remote tip. An address that doesn't answer
refuses the push, unless every ref pushed moves on from a tip this repo holds. The question
may ask you to sign in a second time (a passphrase, a touch key, a name and password), with
at most 90 s to answer. A long first push can take minutes and says how far it is; if you
end it while it checks, nothing has been sent. If the host closes the connection
meanwhile, push an older commit first, then the rest; with a standing branch, push that
commit there (`git branch start COMMIT`, `git push NAME start:refs/heads/ci/start`), since
`main` waits for CI. For each commit sent, read through repo's shared reader as the content
piece's are:

- its added lines and new path names, as the content piece reads them (a merge by its own
  lines), with the allowlists that commit holds;
- its message, through the message piece's sets and rules, and the repo's
  `repo/commit-rules` rules;
- its headers whole (author, committer, a merged signed tag) through secrets' sets;
- a trailer whose key is on `drop-trailer` or `pass-trailer` means a commit-msg hook
  didn't run, and refuses the push when the committer is your identity (secrets'
  `author.name` and `author.email`). A contributor's commit keeps its trailers, and is
  still scanned like any other.

Each tag pushed has every tag object of its chain read the same way: tagger and message,
through the message piece's sets and rules. A tag message gets neither the
`repo/commit-rules` rules nor the leftover-key check, so a `Round:` trailer or a refused
tag pattern in an annotated tag you write by hand goes public; `moxi publishing tag`
writes a release tag's message from the CHANGELOG itself and its `--excuse` reasons,
which the push piece reads like any tag message.

The push piece asks for no word: the word is [push approval](#push-approval)'s. A repo
whose push piece still holds the retired `word-required = true` has every push refused,
naming `moxi publishing approval enable PATH --branch PATTERN` and `moxi publishing enable
PATH --set word-required=`, so no repo loses its approval silently. A push that passes is
logged first, one JSON line in the module's state directory, `pushes.jsonl` (time, repo,
remote, URL, word, refs, commits); `word` is `MOXI_PUBLISHING_PUSH_WORD` as the push
carried it, or null when none (or a blank one) was given, and each ref of a standing
branch names the pattern that allowed it (`standing`). A log that can't be written
refuses the push.

### Standing branches

A branch under a `standing-branch` pattern, such as `ci/x` under `ci/*`, is a standing
branch: one CI runs on, which a tool pushes and removes as it goes. It keeps its own rules:

| what is pushed | allowed when |
|---|---|
| a standing branch created, moved or forced | its new value is a commit (not a tag object) and the tip of the local branch named by the rest of its name: `ci/x` only at the tip of local `x` |
| a standing branch deleted | always, whatever its tip, with no merge check and no fetch first |

What it sends is judged as any push's, with no setting that narrows it; a forced one sends
what the remote and its old tip lack. A tag under the prefix (`refs/tags/ci/x`)
is no standing branch.

A standing branch needs no word from the push piece, and push approval guards one only
where a pattern names it. The publishing remote is the URL git hands the hook that
reduces to the OWNER/REPO in `moxi-publishing.github`; a push of `main` there waits for
CI (below). Only the whole URL in one of the three forms git sends to GitHub reduces:

- `git@github.com:OWNER/REPO`
- `ssh://git@github.com[:PORT]/OWNER/REPO`
- `https://github.com/OWNER/REPO`, or `https://USER@github.com/OWNER/REPO` where USER is
  one or more ASCII letters, digits, `.`, `_` and `-`

each with one `.git` stripped (`R.git.git` reduces to `R.git`), OWNER being letters, digits
and `-`, and REPO letters, digits, `.`, `_` and `-`. Anything else reduces to nothing:
`http://`, a trailing `/` or newline, `ssh://git@github.com:OWNER/REPO`, another host, host
letters in another case, an https USER holding any other byte (git sends
`https://evil.example#@github.com/O/R` to evil.example), and `git@github.com/OWNER/REPO`,
which has no colon and so is a local directory to git.

While `standing-branch` holds a bad pattern (one written into git config by hand, say),
the piece refuses every push, naming it and the `enable` command that fixes it; a hand
edit can't open `main` or a protected branch.

Another pre-push guard that reads this setting must apply the same rules and the same URL
reduction (`moxi_publishing.push.github_repo`), or the two disagree on a push. What the
rules can't stop: a push that skips the hooks (`--no-verify`, plumbing, the GitHub API), and any
commit made public by first making it a local branch's tip.

### A push of main

In a repo whose push piece sets `standing-branch`, a push to the publishing remote (its URL
reduces to `moxi-publishing.github` by the rule in [Standing
branches](#standing-branches)) that creates or moves `main` to commit C passes only when
GitHub has, at C, a run of the workflow the root `pyproject.toml` names as
`check-workflow` (read at C) from a push to a standing branch, in which the `check-job`
job (read at C) concluded `success`:

```sh
git push origin +main:refs/heads/ci/main   # CI runs there; wait for check-job to pass
git push origin main                       # then main may move to that commit
```

GitHub is read as the tag gate reads it (`gh auth token`, only api.github.com, each read
bounded at ten seconds). A job counts by its name, or its name followed by ` (` for a
matrix leg. The jobs read are those of the run's latest attempt, which is what GitHub's
list of a run's jobs gives by default: a job that failed and passed on a re-run counts as
passed, and one that passed and then failed on a re-run counts as failed. A read that
fails, or a missing `check-workflow` or `check-job` at C, refuses, naming which. When
`main` moved on since the run, push the new tip to the standing branch again and wait, or
move `main` to the commit that passed (`git push origin C:refs/heads/main`). The rule adds
to fast-forward only; a push of any other branch or tag reads no CI here.

The rule is a standing-branch repo's, on its way to GitHub. A repo with no
`standing-branch` pattern pushes `main` as it did before the setting existed: with the
forward only, and with no CI read. So does a push of
`main` to any other URL, a mirror off GitHub or a local remote among them, and so does
every push while `moxi-publishing.github` is unset, since no URL then reduces to it.

## Scanning a whole tree

`moxi publishing scan [PATH] [--rev REV] [--from REV] [--ci]` reads every file of the
tree at `--rev` (default `HEAD`) as git stores it, and every path name, as the content
piece reads what a commit adds, with the allowlists of that tree. When `--rev` names an
annotated tag, each tag object of its chain is read too: message (whole) and tagger. With
`--from`, each commit of `FROM..REV` is read whole as well: its message and every header
(author, committer, a merged signed tag), as the push piece reads them. It prints one line
per hit and exits 3 when there is one, 1 when the tree can't be read. `--ci` leaves out the
private names list and the private allowlist, which exist only on your machine, for a scan
run on a server.

The pieces and the scan read git objects, with replace refs off (`git replace` changes
what most git reads see, but a push sends the objects themselves). A file stored with Git
LFS is a small pointer in git; its content goes to the LFS server through git-lfs's own
pre-push hook, and nothing here reads it.

## Releases

Each package of a repo goes to the package index on its own tag, `<distribution>-v<version>`
(`moxi-v0.1.7`, `moxi-comms-v0.3.1`). A tag is read against the workspace members at the
commit it names: the distribution is the member whose name, plus `-v`, is the tag's
longest matching prefix, and the rest is a version in its normalised spelling. A version
is *published* when the index has a file of it that isn't yanked, and *released* when it
is published and tagged.

The repo's release settings sit in its root `pyproject.toml`, so CI reads what your
machine reads:

```toml
[tool.moxi-publishing]
not-ready = ["proj-a", "proj-b"]   # never released from a commit that lists them
ready = ["proj-c"]                 # confirmed
check-workflow = "ci.yml"          # the workflow of the check that must pass on main
check-job = "linux"                # that check's job
full-jobs = [                      # the jobs on the other systems that must pass too
    "other (windows-latest)",
    "other (macos-latest)",
    "secrets-windows",
]
excusable-systems = ["macos", "windows"]   # where a tag may excuse a failed job
```

A package on `not-ready` is still built and tested; it moves to `ready` by its own commit
once you have confirmed it. `ready` is optional. When the table holds it, every member
must be on exactly one of the two lists, so a package added to the workspace later is
never ready until a commit says so: one on neither list or on both counts as not ready,
and `moxi-dev check` refuses it. Without `ready`, only `not-ready` counts.
`check-workflow`, `check-job` and `full-jobs` have no default: without them nothing is
released, and the gate names the missing key. `full-jobs` names each job by its exact
name, a matrix leg as GitHub shows it (`other (windows-latest)`), so a leg missing from
the run refuses rather than passing on its siblings.
`excusable-systems` names the systems, from `linux`, `macos` and `windows`, on which a
tag may excuse a `full-jobs` job that did not pass. It defaults to none: left out or
empty, every `full-jobs` job must pass. Which systems to list is your project's choice;
a value that is not a list of those names refuses check 3. `check-job` is never
excusable, whatever the setting says.

### The tag gate

One gate decides whether a tag may release, run alike by `moxi publishing tag`, the push
piece and the release workflow's `ci gate`. For a tag on commit C naming package D at
version V:

1. **shape**: the tag is annotated and peels, through tag objects only, to C; D is a
   member at C and V is its `project.version` there;
2. **changelog**: D's `CHANGELOG.md` at C has `## V (YYYY-MM-DD)` as its first version
   heading, and no other heading names V (a merge can leave it twice, and the release
   notes carry only the first);
3. **main and green**: C is on the first-parent line of main, and GitHub has a run of
   `check-workflow` from a push to main at C in which `check-job` and every `full-jobs`
   job concluded `success`, or was excused (see
   [The jobs on other systems](#the-jobs-on-other-systems));
4. **ready**: D is not on `not-ready` at C, and is on `ready` where the table keeps it;
5. **siblings**: each requirement D places on another member admits at least one
   published version of it (an extra's are reported, not checked);
6. **new**: the index has no file of D at V; or, when the release workflow has built the
   files, every file the index holds at V is one of them, so a release that stopped
   halfway can be run again;
7. **catalogue**, for the core `moxi` only: every entry of its catalogue has a released
   version or says `unreleased = true`.

Checks 3, 5, 6 and 7 read GitHub's API and the package index, ten seconds at most each,
with the token `gh auth token` gives where there is one (sent to api.github.com only); a
read that fails refuses. `MOXI_PUBLISHING_GITHUB_API_URL` and `MOXI_PUBLISHING_PYPI_URL`
point the reads elsewhere.

### The jobs on other systems

Check 3 holds a release to more than `check-job`: in the same run of `check-workflow`,
from a push to main at C, each name in `full-jobs` must match a job of exactly that name,
and every such job must have concluded `success`. A name with no job in the run refuses,
naming it, and so does a job concluded any other way (`failure`, `cancelled`, `skipped`,
`timed_out`); a job still queued or running refuses with "wait for it". A
`continue-on-error` job that failed reports `failure` to the jobs list, so it holds the
release though the run went green. The jobs read are those of the run's latest attempt,
which is what GitHub's list of a run's jobs gives by default: a job re-run to green
counts as passed, and one that passed and then failed on a re-run counts as failed. When
the check passes, each `full-jobs` job's conclusion goes in the gate's notes, which
`moxi publishing tag` and `ci gate` print; when it refuses, the notes name each one too.

A `full-jobs` job that did not pass may be excused, on a system `excusable-systems`
names. The tag's message ends with one line per excused job, `Excused: JOB (REASON)`,
JOB being the job's exact name and REASON public text such as a test name or an issue
link. Check 3 takes the excuse only when the job's system is one `excusable-systems`
names, and reads that system from the job's runner labels in GitHub's jobs list, never
from its name: a label starting `ubuntu-`, `windows-` or `macos-`, or a self-hosted
runner's `Linux`, `Windows` or `macOS` label, matched without regard to case. Labels that
name no system, or more than one, refuse the excuse; two labels naming one system
(`ubuntu-latest`, `ubuntu-24.04`) are one. A job missing from the run is never excused,
since nothing tells its system: a rerun that runs it is the way through. Nor is
`check-job`, or a job still running. An `Excused` line that names no `full-jobs` job
excuses nothing, and the notes say so. Each job excused shows its reason in the gate's
notes, in the release workflow's gate summary, and in the GitHub Release's notes.

Only the names in `full-jobs` are read. Moxi's own list names every job of a whole run of
`ci.yml` except its `pick` job and `check-job`, on Linux, Windows and macOS alike: the
Linux legs `web (ubuntu-latest)`, each `browser (<module>, <browser>)` (a module whose
tests run in parts has `browser (<module>, <browser>, k of n)`, one per part) and
`browser (every part)`, and on Windows
and macOS the `web`, `other (<system>, <group>)`, `rounds-windows` and `rounds-macos`
(`first`, `rest`), `every-os` and `browser-other` legs, and `secrets-windows`, a job with
no matrix. The jobs a whole run schedules come from `tools/ci/pick.py`'s table, and
moxi-dev's tests hold the list equal to it, so a job added to the table is a job the gate
reads.

### Setting the next version

A build writes its CHANGELOG lines under `## Unreleased` and leaves `version` alone; the
release sets the version. `moxi publishing bump PACKAGE... [--part patch|minor|major]`
(default `patch`), run on a build branch, makes one commit's worth of edits and leaves them
unstaged: each package's `[project] version` goes to the release's, and its floors on the
other packages of the workspace rise (below); its CHANGELOG's `## Unreleased` heading
becomes `## <version> (<today>)` under a new empty `## Unreleased`; each README link into
the repository moves from the old release tag to the new one; then `uv lock` runs.

The version comes from the CHANGELOG. When `project.version` is the version of the newest
dated heading (`## V (YYYY-MM-DD)`), the release raises it by `--part`. When it is above
that heading, or nothing is dated yet, it is *undated*, and the release takes it as it
stands, or the newest dated version raised by `--part` when that is higher. A version a
heading dates is never dated again. When the dated version has no release tag here, the
run still releases the next one and says the dated one stays untagged; if that version's
release commit is still waiting for its tag, discard the edits and tag it first.

A release takes along what it depends on. A package the run's packages require in
`dependencies`, directly or through others, has *unreleased changes* unless all three
hold: the repo has its release tag at its `project.version`; its `## Unreleased` section
has no line; and no file in its folder differs between that tag's commit and the work
tree, untracked files included. Its folder is its path in the workspace (the whole repo
less the workspace's `uv.lock` for a root package), less its top-level `tests` folder and
any other package's folder inside it. A run that leaves out such a package is refused, with the command that names
it too (`moxi publishing bump top mid core`). A version a CHANGELOG dates with no release
tag here counts as unreleased: if it was released, fetch its tag (`git fetch --tags`); if
its release commit waits for its tag, tag it first. An extra never adds a package to the
run, and never refuses one.

Each released package's floors on other packages are set to the versions the run leaves in
the tree, the versions its tests ran against:

- in `dependencies`, the floor (`>=`) is the other package's new version when it is in the
  run, else its `project.version`, which is then released and unchanged;
- in an extra, the floor rises the same way only when the other package is in the run or
  released at its `project.version`; otherwise it stays and `bump` prints a line saying
  so. The release test (`ci siblings`) still installs such an extra at the lowest version
  its floor admits, so code that needs the newer package fails before upload; add that
  package to the run to raise the floor;
- a ceiling (`<0.2`) is kept, after the floor, and a requirement with no version gains a
  floor; a requirement on the package itself (`proj-a[extra]`) or on a package outside
  the workspace is left as written.

It refuses, changing nothing:

- a run that leaves out a package with unreleased changes that its packages require, or
  that needs one the tag gate's check 4 would refuse;
- a floor to set on a requirement written with a clause other than `>=` and `<` (such as
  `>`, `==` or `~=`), or as a URL: write it with `>=` and `<`, or set the floor by hand;
- a `project.version` below the newest dated heading;
- a package the tag gate's check 4 would refuse (on `not-ready`, or, where the table keeps
  `ready`, on neither list or both), with check 4's text, since its tag could never be
  made;
- a CHANGELOG with no `## Unreleased` heading or with more than one (a merge can leave
  two, when both sides opened the section; join them), or whose section is empty: write
  what the release changes;
- a requirement a package places on a bumped one (a ceiling such as `<0.2`) that the new
  version breaks; change that requirement in the same commit;
- a cycle in the `dependencies` of the packages named, which no tag order can release.

Last it prints the order to tag the packages in once the commit is on main, read over
`dependencies` only: each package after the packages of the run it requires, with a line
to wait until those are on the package index, since the gate's check 5 refuses a tag until
each sibling it requires is published. Extras don't order the run.

### Making a release tag

`moxi publishing tag PACKAGE [--rev REV] [--remote NAME] [--excuse JOB=REASON]...` runs
the gate at REV (default: the tip of main as `refs/remotes/origin/<main>` has it, so fetch
first) and, when every check passes, makes the annotated tag, whose message is the
package's CHANGELOG section. It pushes nothing: `git push origin <tag>` does, and the
push piece runs the gate again. It prints each check, and exits 3 when the gate refuses.

Each `--excuse` excuses one `full-jobs` job that did not pass
([The jobs on other systems](#the-jobs-on-other-systems)): JOB is its exact name, and
REASON one line of public text, such as the failing test or an issue link, since the tag
message goes public. The tag's message gets one `Excused: JOB (REASON)` line per excuse,
in the order given, after the CHANGELOG section. The gate runs with those excuses, and
`tag` makes no tag when it would not take each one: a job the setting or its runner
labels leave unexcusable, one missing from the run or still running, `check-job`, a name
`full-jobs` doesn't hold, a job named twice, an empty reason, and a job that passed,
which needs no excuse.

### The first release of a workspace

Every package requires the core, and check 5 wants a published version of each member a
package requires, so the core `moxi` is released first, at a version every member's
requirement on it admits. Its catalogue marks `unreleased = true` on each module with no
released version, which check 7 then passes; until a later core release drops those
marks, `moxi install <module>` from that core wants `--from`. The other packages follow in
dependency order, each after every member it requires (here `moxi-secrets` and
`moxi-repo` before `moxi-publishing`, and `moxi-publishing` before `moxi-dev`), one tag
per push. Each release goes through the gate and the `pypi` environment's approval before
the next tag is pushed, since check 5 of the next one reads what the index holds. A core
release after a module's first release drops its mark.

Before that first tag, `main` itself goes public on a commit `check-job` has already
passed on another branch ([Moving main](#moving-main)), and the gate's check 3 waits for
the run of `check-job` that the push of `main` starts.

### The workflow files

`moxi publishing workflows write [PATH]` writes two files into the repo's
`.github/workflows/`, replacing what is there; commit them.

- `publishing.yml`, the public scan, runs on every push to any branch and every tag:
  `moxi publishing scan --ci` over the pushed commit's tree, the commits the push brings
  (those not on the default branch, for a new ref) and a pushed tag. A hit fails the check
  and blocks nothing.
- `release.yml` runs on a pushed release tag, or on `gh workflow run release.yml --ref
  <tag>`. Its jobs run in order, each needing the one before: the gate; the public scan of
  the tagged tree; one build of the sdist and wheel, tested from a fresh install within
  120 minutes; the published-siblings test of that build, at the newest siblings admitted and at the
  lowest set that resolves in two jobs side by side (`ci siblings --resolution`), neither
  stopping the other, each within its own 120 minutes; the gate again, judging the files
  the index may
  already hold against that build; the upload to the index, in the `pypi` environment;
  and the GitHub Release, with the CHANGELOG section and the excused jobs as its notes.
  The file's opening
  comment says which re-run is for which failure.

The build takes its build tools from `.github/build-constraints.txt` when the repo has
that file: `uv build --build-constraints .github/build-constraints.txt --require-hashes`,
so each tool the packages' `[build-system]` needs, and each of its own requirements, is
the version the file names and must match one of its hashes; one missing or not matching
stops the build. Without the file the build takes the newest versions the packages admit,
as before, and a warning on the run says the build tools aren't pinned. The siblings
`ci siblings` builds from the tagged tree take the same file. Make or refresh it at the
repo's root with one command, naming what your packages' `[build-system]` requires and
the Python the release job uses:

```sh
echo hatchling | uv pip compile - --generate-hashes --universal --python-version 3.12 --output-file .github/build-constraints.txt
```

Each job holds `contents: read` only, but for `actions: read` where the gate runs and
where the build writes the notes, `id-token: write` for the upload and `contents: write` for the GitHub Release. The
upload uses no stored token: it needs a trusted publisher on the index for each package
(this repo, `release.yml`, environment `pypi`), and a `pypi` environment on GitHub whose
required reviewer approves each upload. The upload job runs none of the repo's code,
only the pinned actions that fetch the build and upload it: the one job that can get an
upload token runs nothing a commit changes but the workflow file itself.

The gate in CI is a third check, not a wall: the run uses the workflow file and the code
of the tagged commit, so a bad commit can change both. What holds against one is the
`pypi` environment's required reviewer, who approves each upload on GitHub before
anything reaches the index, and the trusted publisher's environment claim: the index
hands a token only to a job of `release.yml` running in the `pypi` environment.

The steps the workflow runs:

- `moxi publishing ci gate TAG [--github OWNER/REPO] [--artifact DIR]`: the gate, with
  main read from `origin/<the default branch>`. Without `--artifact` a version the index
  already holds files of passes check 6, since the verify job runs the gate again with
  the build's files. When it passes with excused jobs and `GITHUB_STEP_SUMMARY` names a
  file, as in GitHub Actions, it adds each excused job and its reason to that step
  summary.
- `moxi publishing ci notes TAG [--github OWNER/REPO]`: the tag's CHANGELOG section,
  then, under `### Excused jobs`, each job the tag's message excuses that the gate takes,
  with its reason: one whose latest attempt in main's run did not pass; then, under
  `### Siblings tested from the tagged tree`, each sibling `ci siblings` builds from the
  tagged tree, by name and version. An excuse of a job that went green on a rerun after
  tagging is left out. GitHub is read only when the message excuses a job. Notes longer
  than GitHub takes for a release (125,000 characters, less a room of 5,000, counted as
  UTF-8 bytes with each line's end as two, at least what GitHub could count) are cut: the
  section ends after the last whole entry that fits (a top-level bullet with its
  continuation lines and nested bullets; no code fence left open, no subheading left
  empty), closed by a line saying so that links the package's CHANGELOG at the tag on
  `--github`'s repo or `moxi-publishing.github`'s, or names it when neither is set. The
  excused jobs and the siblings after it stay whole. An entry too long by itself is cut
  inside, at a line's end or within its first line; parts after the section too long by
  themselves leave the section out and are cut the same way.
- `moxi publishing ci siblings TAG --artifact DIR [--resolution highest|lowest-direct]`:
  the package's whole test suite from a fresh venv that holds only its wheel, its
  published siblings, its extras, and the tools of its own `dev` dependency group at the
  versions `uv.lock` pins. It runs once with the newest published siblings each
  requirement admits and once with the lowest set that resolves, or only at
  `--resolution`, and reports a sibling the resolver had to raise above its floor, with
  what raised it. A required sibling with no published version it admits refuses, naming
  it: release that one first. Before any test runs, the run fails if the package imports
  from anywhere but the venv's site-packages. The suite runs with `MOXI_TEST_TIMED=hold`,
  over any value the job had, so its timed tests are held as the land check
  (`moxi-dev check`) holds them and run only in `moxi-dev timed`; a timing bound never
  runs on the release's runner.

  An extra is installed when each sibling it names is served, and otherwise left out and
  reported, never failed, its tests skipping:

  - by the index, when a published version admits the requirement; such a sibling comes
    from the index at both resolutions, even where the tree holds a newer version;
  - by the package's own wheel, when the requirement names the package itself and
    admits the version being released; the extras it names are added to the wheel's
    install line, and each sibling they require is served the same way;
  - from the tagged tree, when the sibling is on `ready` there (check 4's reading), at a
    `project.version` the index lacks and the requirement admits: a sibling releasing
    alongside, so the extra's tests run against the code that ships with it. The sibling
    is built from the checkout as the release builds a package (`uv build --package`),
    into a temporary folder of its own, never `DIR`, which the publish job uploads; the
    venv names it by its wheel at both resolutions. Each sibling its own `dependencies`
    (and the extras named on it) require on other members is served the same way, or
    the extra is left out, naming it. The run prints each sibling built, and in GitHub
    Actions adds them to the step summary under the heading `ci notes` uses.

  A sibling that is not ready is never built, so a module not yet confirmed never holds
  the others; a ready one whose code at the tag is broken fails the extra's tests, so
  the release waits on its fix.

  No other workspace member is installed, save one: when the `dev` group names
  `moxi-dev`, whose pytest plugin the package's conftest loads, it is installed from the
  checkout with `--no-deps`, beside pytest, pytest-xdist and pytest-timeout at
  `uv.lock`'s versions, after the siblings are resolved, so it never moves them.

## GitHub's side

The local guards can be skipped (`--no-verify`, a tool that runs no hooks), so GitHub
checks too. `moxi publishing github show [PATH]` reads, with [gh](https://cli.github.com),
the GitHub repo `moxi-publishing.github` names and prints each field unlike what a
public repo expects; `moxi publishing github apply [PATH]` writes those that differ.

- Ruleset `moxi-main` on the push piece's `main` branch: no deletion, no force push, and
  the check the root `pyproject.toml` names as `check-job` required, from the GitHub
  Actions app only (so a commit status another token posts under that name doesn't
  count), not strict (the commit need not be up to date with `main`).
- No other branch ruleset: other branches are created, updated and deleted freely; the
  push piece keeps a branch from being deleted before it is merged.
- Ruleset `moxi-tags` on every tag: no update, deletion or force push.
- Ruleset `moxi-tags-create` on every tag but release tags (`*-v*`): no creation.
- Each ruleset active, with no bypass actors, and each rule compared with its
  parameters (the required check's name, its app, strictness), not by type alone. A
  parameter publishing doesn't set (`do_not_enforce_on_create`, say) is GitHub's: a
  rewrite keeps it as GitHub holds it.
- Secret scanning with push protection, which needs admin access to read. With push
  protection on, GitHub refuses a push it finds a secret in, a push of `main` included,
  and links a way past it.
- Environment `pypi`, deployable from release tags only, whose required reviewer is the
  account `gh` is signed in as, allowed to approve its own runs since that account
  pushes the tags.

`show` also names a push piece `main` setting unlike the repository's default branch.
The trusted publisher each package needs on the package index can't be read from
GitHub; `show` says what each needs (this repository, `release.yml`, environment
`pypi`), to set on pypi.org. `apply` deletes no ruleset and changes no branch: an
unexpected branch or tag ruleset and a `main` unlike the default branch are printed
for you, with the command that would remove the ruleset.

`check-job` is read from the root `pyproject.toml` in the work tree, as the tag gate
reads it. Without one there is no check to require: `show` names the missing key, and
`apply` writes `moxi-main`'s other rules, keeps a required check GitHub already holds,
and prints the check as left.

### Moving main

Once `moxi-main` requires `check-job`, GitHub moves `main` only to a commit that check
has already passed on: a direct push of `main` passes only when the same commit has a
successful run of `check-job` from another ref, any branch. In a repo that sets
`standing-branch`, the push piece asks the same before the push goes, from a standing
branch only ([A push of main](#a-push-of-main)). So
each push of `main` goes:

1. push the exact commit `main` will point at to a standing branch (after a merge, the
   merge commit itself, not the tip of the branch merged);
2. wait for that branch's `check-job` run to go green;
3. push `main`. A push of `main` before that run has passed is refused, and nothing is
   lost: push again once it has.

**Your CI must run `check-job` on pushes to branches other than `main`.** A workflow
that runs it only on `main` can never pass first anywhere else, and after `apply` no
commit could ever reach `main`. `show` and `apply` print a note saying so whenever
`main` would require after `apply` a check it doesn't require today, a `moxi-main` that
lists the check but isn't in force on `main` included; read your workflow's `on: push`
trigger before you run `apply`. The note errs toward being printed: another ruleset
counts as requiring a check on `main` today only when it is active, has no bypass actors,
names `main` without a pattern, and has no exclusion that might leave `main` out.

### Testing the required check once

How GitHub judges a direct push against a required check is worth seeing once before a
repo relies on it. In a throwaway public repo under your account:

1. Give it a `.github/workflows/ci.yml` with one job, `linux`, that runs on pushes to
   every branch, and `check-job = "linux"` (with `check-workflow = "ci.yml"`) in its root
   `pyproject.toml`'s `[tool.moxi-publishing]`.
2. Clone it, `moxi publishing enable` the clone with `--github OWNER/REPO`, then run
   `moxi publishing github apply` on it.
3. One commit: push `main` to a commit no run has seen; it must be refused. Push the same
   commit to `ci/probe`, wait for `linux` to go green there, then push `main`; it must
   pass.
4. Two new commits where only the tip is green: push the tip to a branch, wait for green,
   then push `main` to the tip; it must pass.
5. Two new commits where only the earlier one is green: push the earlier commit to a
   branch, wait for green, then push `main` to the later one; it must be refused.

Delete the repo after. If any step goes the other way, don't rely on the required check
until you know why.

## Doctor

`moxi doctor publishing` reads each repo repo has indexed, and uses no network. It fails
a repo marked public where a piece is missing or disabled; a repo that keeps a clean
history where the message or content piece is missing or disabled; a piece registered
where the repo isn't marked as it needs (clean or public for the message and content
pieces, public for the push piece); a hook command repo wrote for the pieces that runs another
interpreter than the one `enable` recorded in `moxi-publishing.interpreter`; and a repo
where a commit-msg hook of its own runs after the pieces while the message piece's
`drop-trailer` names `Commit-Check`, or holds no value, which reads as the seed that
names it: that hook would never see the line. It warns when the repo's `user.email` (or
`user.name`, when secrets' author has no email) isn't secrets' `author.*`, since the push
piece then reads none of the repo's commits as its own and refuses no leftover drop or
pass key; when `moxi-publishing.github` is unset; when `publishing.yml`, the public scan
GitHub runs on every push, is missing (a missing `release.yml` only means the repo
doesn't release); and when a workflow file `workflows write` writes is there but differs
from the template; and, once, when secrets' private names list is empty and when the
push log can't be written. It fails a push piece that still holds the retired
`word-required = true` (every push is then refused), naming both commands that move it to
push approval, and warns where it holds any other value.
A repo left out of project add gets one more `ok` row, `repo <root> project add`,
saying so. A public repo whose next push owes a full scan, because secrets' private names
changed since a branch's last whole-tree scan passed, or none has run yet
([The push piece](#the-push-piece)), gets one more `ok` row, `repo <root> full scan`, saying so.

For a repo whose push piece sets `standing-branch`, it fails a bad pattern (the piece then
refuses every push) and an unset `moxi-publishing.github` (no push of `main` then waits
for CI), each with the `enable` command that fixes it. It warns when no push URL of the
remote `origin` reduces to `moxi-publishing.github` by the rule in [Standing
branches](#standing-branches), naming each URL: a push of `main` there waits for no CI. The URLs are git's own (`git remote get-url --push --all origin`): `pushurl` where
set, else `url`, after `insteadOf` and `pushInsteadOf` rewriting, as git hands them to the
hook. A repo with no `origin` warns the same way. Otherwise the repo's `ok` row names the
patterns.

## Provenance rules

Shapes that point into notes, sessions or messages a reader of the public repo can't
follow. Each is on by default; `provenance.rules` in `moxi config publishing` lists those
that run.

| rule | applies to | shape |
|---|---|---|
| `session-link` | messages, files | a harness session URL: a Claude Code session, a Codex cloud task (`chatgpt.com`, then `/codex/tasks/` and an id), a Grok share (`grok.com` or a host under it, then `/share/` and an id), an OpenCode share (`opncd.ai`, then `/s/` and an id); Muse has none |
| `session-pointer` | messages, files | 8 or more hex digits, `@`, an ISO date |
| `message-id` | messages | `comms:` and digits, `msg` and digits, or 12 or more digits |
| `quoted-ruling` | messages | a ruling tag on a line that also holds a quoted passage |
| `ruling-tag` | files | a design or review tag |
| `round-pointer` | files | `round <home>/<slug>`, or a memory key (moxi-dev's tag check reads this rule and `ruling-tag`) |

## Install

Linux, Python 3.12 or later, git 2.39 or later, and [uv](https://docs.astral.sh/uv/).
`github show` and `github apply` need [gh](https://cli.github.com), signed in.

```sh
uv tool install moxi
moxi install publishing
```

## Dependencies

`moxi`, Moxi's core; `moxi-repo`, which runs the git hook pieces; and `moxi-secrets`,
which holds the pattern sets and lists the pieces read.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-publishing-v0.1.1/packages/publishing/LICENSE).
