# Changelog

## Unreleased

- Interface 6 adds batch blob readers and a shared push scanner. Callers supply the scan
  for whole changed files, commit messages and new file names.
- Give Git hook and committer doctor warnings plain problem sentences and separate
  the instructions from the commands where possible. Add a short module summary.

- The Git hooks page shows today's refusals and breaks per repo. Open a repo for
  details and the earlier days, up to 30 days in the page's time zone. When a
  history file filled up, the page shows the counts as lower bounds.
- Git hook history omits optional text that cannot be written as UTF-8. If a piece's
  record fails, the runner still tries to keep the other pieces' records.
- A git hook piece that refuses or breaks leaves one record in the repo's git folder,
  `moxi-repo/hook-history/`, one file per UTC day, kept 30 days: its id, the event, the
  time, and only what it handed over. A declaration may name `reasons`, and
  `Outcome.refuse` takes `reason`, `file` and `history_line`; repo's interface is 5.
  commit-rules and commit-proof name their reasons, and commit-rules hands over its first
  problem's line. The git hook's answer is the same when a record can't be kept.
## 0.1.4 (2026-12-24)

- On Windows, a program named without a folder is looked up on `PATH` by the git hook
  runner, as on Linux and macOS. Programs start with the environment the command was
  given: a git hook piece's `ctx.git` gives git a copy of it.
- Inside repo, `gitconf.check_shims`, which nothing used, is gone. `add` still refuses a
  shim it can't place, and `refresh` and `enable` still name it, in the same words.
- The Git hooks page is drawn with the shell's ui kit: a header with its title, a summary
  of its counts and when it was read, and `Add a repo`; what needs you in one box; and
  `Repos` as one table of the kit's rows, with columns for the repo, its pieces, its state,
  its latest news and its act, the projects with no hooks in a `No hooks` group of their
  own, and a chevron that opens a row in place. A need's news is the row's problem line;
  the rest is its latest news.
- repo's `git()`, `git_env()` and `RefTransaction` run git through the core's `moxi.git`,
  with the same arguments, results and exceptions. Git is looked up on `PATH` on every
  system, and a background process opens no console window for each one on Windows.
  The read of `core.sshCommand` before a command that reaches a remote now counts toward
  that command's time limit, and when git doesn't answer it the command isn't started,
  where before it went on in ssh's batch mode without the repo's own ssh. The committer
  then says that the push was not started and why, and sends the same piece on the next
  try.
- `outgoing`, in interface 4, lists the commits a push sends, from the branches and tags
  its address lists; `in_parts` hands them out 200 at a time and says how far it is;
  `read_added` takes `url=`.
- A git hook piece's `ctx.git` ends the whole process tree at its time limit on Windows.
- The record of a push that ran out of 32 minutes gives the command to push once by
  hand.
- The committer no longer stops on a tracked folder replaced by a link, or on a pass with
  tens of thousands of new files. Tracked paths under a folder that is now a link (or a
  junction) leave the pass's index, with nothing on disk touched or followed, so the
  commit holds them as removed; each is named in `CommitResult.left`, and the spec's
  state keeps the folder (`behind_link`, in `moxi repo specs --json` too) while it is
  still a link, shown at once by a new doctor row, `spec ROOT NAME behind a link`. Paths
  are staged in batches (`ADD_BATCH_PATHS`, `ADD_BATCH_BYTES`), each `git add` under its
  own limit; a batch that runs out of time is left out and named while the others are
  committed, a batch git refuses is cut down to the paths it refuses, and a pass stages
  at most `ADD_PASS_PATHS` paths, the rest waiting for the next pass.
- Three more facts for the git hooks page. A piece left behind by a module's uninstall
  says when that module went (`inkwell was uninstalled at 16:10 and left its piece`):
  the install listener keeps one time per module and forgets it on a reinstall. A spec
  keeps when the committer last pushed each branch, and when a branch's run of failed
  pushes began (one `since` per failing branch, dropped once a push clears it): `last
  pushed <t>`, and `since <t>` on a failing push. A `Spec` takes `doc`, its one line,
  and `timer`, the `<module>/<name>` of the timer that runs it; the opened `Auto-commit`
  row shows the line and, with services installed, links the timer's row. A module
  answers for its spec with the words its config gives now through the entry-point group
  `moxi.repo.specs` (`<module>.<name>` for the spec `<module>/<name>`), so a config change
  can't leave saved words or a Services link behind; a spec no module answers for shows
  its saved words while its module is installed, and none once it is gone. `doc`,
  `timer` and the `moxi.repo.specs` group are interface 4.
- The committer's lock and the hooks lock no longer give up a few ms before their wait
  on Windows under Python 3.13 and later.

## 0.1.3 (2026-12-18)

- `moxi_repo.api.reads_anonymously(url)` says whether a remote reads with no
  credentials, asking its https form with a clean git environment.
- The committer no longer stages in the work tree's index. A pass reads `HEAD` once,
  stages, judges and drops in an index of its own built from that commit, runs the
  pre-commit, prepare-commit-msg, commit-msg and post-commit hooks itself with `git hook
  run`, makes the commit with `commit-tree` and lands it only while the branch still holds
  the commit it started from (else it starts again once, then ends `index-busy`). Before,
  a hook that unstaged a path from git's commit index, a failed undo, or a pass killed
  after `git add` could leave its staging in the shared index, and every later pass then
  left those paths out as "staged by someone else". A path a hook takes back out is now
  left out as "dropped by a git hook". A prepare step's `ctx.git` reads the pass's own
  index. After landing, the work tree's index is caught up under git's index lock; what
  can't be is kept as a debt in the state file, shown in the pass's line and a doctor
  record, and paid first by the next pass that holds the committer's lock, throttled ones
  included, to the index of the work tree the commit landed from, found again after a
  move. The `stranded` record an older committer kept is released once and no longer
  written. `index-busy` names its cause; only git's index lock counts toward the
  stale-lock record. Automatic maintenance no longer runs under the pass's index; the
  pass runs `git maintenance run --auto` once after landing. The unborn-branch,
  split-index and linked-worktree tests also run on Windows.
- The committer pushes a branch too far ahead of its remote in pieces. A push was one
  `git push` capped at 120 s, all or nothing, so a pile bigger than that never went up
  and every try failed the same way while the pile grew. Now a push that runs out of
  time or drops its connection while the remote answers `git ls-remote` halves the next
  piece, a fast-forward push of an older commit on the branch's first-parent line, and a
  piece that went up in under 60 s doubles it; one piece goes per pass until the branch
  is level. A single commit too big for 120 s gets twice the time on each try, up to
  1920 s. After any failed push the committer reads the remote's tip and moves the
  remote-tracking ref to it when it is on the branch, so a push the server finished, or a
  push from another clone, is counted, not retried. Resizing a piece writes the doctor's
  warn row and opens no push record. The spec's state entry keeps `push_step`;
  `moxi repo specs --json` gains `push_step`, and `CommitResult` gains `pushed_part`
  (`moxi repo commit --json` and the result's line show it). A branch still going up in
  pieces stays in the push set, and in the doctor's push rows, after HEAD leaves it.
- A push a pre-push hook refused reads as `the pre-push hook refused the push: <its first
  line>`, with its lines in the push record, and one killed at the time limit while the
  hook ran reads as `the pre-push hook ran past <limit> s judging <n> commits of
  <branch>`. Both read as `<remote> did not answer within 120 s` before.
- The Git hooks page draws an act's answer once it has read the repos again after it.
  It drew the answer first, so the read landing a moment later could move the confirm
  under a press of its new button: after `This changed since you looked:`, a press of
  `Add <piece>` could miss and send nothing.
- Interface 3 adds `moxi_repo.api.read_added`, the one policy-free reader of what commits
  or the index add. It accepts revision arguments, exact commits, pre-push updates or the
  index; reads only the requested headers, message, added lines, new paths and changed
  blobs; intersects merge additions across parents, numbering each new path among the
  first diff's new files so one a merge drops leaves a gap; leaves a gitlink (a submodule's
  commit) out of the changed blobs; and ignores replacement refs,
  renames, text conversions and external diff drivers. Headers and messages keep their
  stored bytes with surrogate escapes, and each batch says whether Git converts the whole
  commit from its declared encoding, as Git itself answers. `identity(batch, header)` gives
  the author or committer exactly as `git log --format=%an <%ae>` (or `%cn <%ce>`) prints
  it in the reader's `to` encoding, so Git's encoding names and fallbacks hold; an unknown
  or invalid encoding leaves every field stored as-is instead of breaking a scan. The shared `FileChange`, `parse_patch`, `ReadError` and `ScanError`
  names belong to the same interface.
- Every time repo shows follows the core time zone and clock settings: the `refused
  since` line of `moxi repo specs` (an epoch number before), the doctor's `last commit
  at` and `last pass ... at` rows (UTC ISO before), the committer's record text (the
  machine's zone and a 24-hour clock before), and the page's times, day words and
  `Today`, whose day is now cut in the setting's zone. The page uses ui's shared
  formatter. A time in another year now shows its year: the page's `2025-10-10 08:52`
  and the committer's `refused since 2025-11-05 14:05`, where they read `Oct 10 08:52`
  and `Nov 5 14:05`. repo needs moxi 0.1.13 or later, and its `ui` extra moxi-ui 0.2.9 or later.
- The package metadata names Linux, macOS and Windows as the systems CI covers.
- A refused commit's line says `repo:` once (`repo: demo/snap refused: pre-commit refused
  by demo/gate: ...`); `Result.detail` no longer repeats the piece's `repo: ` lead.
  `git-hooks list` heads an indexed repo it can't open with `gone` or `git can't read
  it`, in place of `git unknown, none yet mode`.
- During a replay, `repo/commit-proof` recognizes a matching line for the resolved tree;
  other replay messages continue to pass, and every line it reads is dropped.
- The commit-proof replay piece keeps a local record when amend or rebase preserves
  the proved change, shared by all linked work trees.
- New `moxi repo proof RANGE [PATH] [--json]` reports local proof for each commit and
  prints the amend or interactive-rebase steps for an unproved commit.
- Commits accepted by a matching line or repo's committer are added after commit to the
  local proof record; a failed pending write refuses before the commit is made.

- A `project-facts` component for the Projects page: `a git hook broke at <time>` on
  the row of a project whose repo has a broken hook, and the opened project's `Git
  hooks` row, linking to the page at `project/<key>`. A refused commit is not counted
  as broken.
- `Add a repo` reads the typed folder's plan through moxi-ui's `readLater`, so the page
  root's `data-reading` mark counts that read from the keystroke until the plan is drawn,
  and a test's press waits for it. A user sees no change. The `ui` extra asks for moxi-ui
  0.2.8 or later.
- The page's `Reading…` line, while its first read is out, shows once that read has
  been out 400 ms in every browser. In Firefox it could stay blank until something
  else redrew the page, since the page checked the wait against `Date.now()`, which
  Firefox coarsens. It now takes the wait from moxi-ui's `WaitClock`, so the `ui` extra
  asks for moxi-ui 0.2.6 or later.
- `repo/commit-rules` takes a `tag-check-trailers` setting, `true` or `false`. When true,
  the repo's tag patterns are matched against every line of the trailer block too,
  continuation lines included; off, as before, the trailers are not read for tags. The
  push piece's check of commit-rules at push and `moxi repo rules` read it the same way;
  `rules` prints `- no text matching, trailers included:` for each pattern where it is on.
- `repo/commit-proof` drops the `Commit-Check` lines it read from a message it passes,
  with the lines continuing them, so the line is not in the commit. On a clean merge only
  the lines holding the merge's own value go. A refused message, and a commit repo's
  committer makes, keep theirs.
- The git hooks page is redrawn on ui's row element. `Hooks` gathers what needs you
  (problems, failing auto-commits, open records) under one verdict line; `Repos` has a
  row per repo that opens in place with its events, today's records, auto-commit, rules,
  git and commands; `Pieces` lists every offered piece. From the page you can add pieces
  to a repo, add a repo, turn a piece on and refresh a repo. Each act first shows all it
  would write, and is offered only when it would change something. Turning a piece off
  and removing one stay commands to copy. repo's `ui` extra needs moxi-ui 0.2.3 or later.
- `moxi_repo.api.plan_add`, `plan_enable` and `plan_refresh`: what `add`, `enable` and
  `refresh` would write in a repo, read without writing or taking a lock, with a digest
  of it. The three verbs take `expect`, that digest, and write only if the plan they make
  again under the repo's lock has it; otherwise they write nothing and raise
  `moxi_repo.api.Changed`, which holds the new plan. Given `within`, a plan or verb
  refuses a repo outside that folder.
- Every command that writes a repo's hooks holds a lock of that repo's own
  (`moxi-repo/hooks.lock` in its common git dir). One that waits more than 10 seconds for
  another exits 75 and writes nothing.
- A `moxi_repo.api.Failure` carries `reason`, one of `REFUSAL_CODES`, and `partial`, true
  when it came after the first write. A problem (`moxi_repo.api.Problem`) carries `code`
  (one of `PROBLEM_CODES`), `piece`, `event` and `refresh`, true where `git-hooks refresh`
  fixes it.
- `git-hooks list --json` gives each event's `existing_hook`, the user's own git hook
  there, and each repo's `own_hooks`. A repo git can't read names git's reason.
- A folder that isn't there now reads `no git work tree at <path>: not a directory`
  (was `no git work tree at <path> is not a directory`), as git's own reasons read.
- `moxi repo specs --json` gives a run of failing passes' start and count
  (`error_since`, `error_passes`), as for refused and index-busy passes, and
  `index_stale` once git's index lock has been held for five passes in a row. The
  committer's records count passes in words that agree (`1 pass`, `2 passes`), and say
  when in a local clock time (`since 14:05`, `since Nov 17 14:05` on an earlier day),
  not a UTC stamp. A refused pass's record no longer counts the passes: the spec's
  `refused_passes` does.

- The doctor's `projects` row, `off` while projects is not installed, now says so in a
  field of its own: `moxi doctor --json` writes `"needs": "projects"` on it. The row
  for a projects that is installed but broken carries none. Its words are unchanged.
  repo needs moxi 0.1.10 or later.
- Every setting carries page fields, which `moxi config repo show --json` prints and
  the settings page draws: a plain label, a line where the label can't carry it, and
  words for each git hook mode. repo needs moxi 0.1.9 or later.
- `moxi_repo.commit_rules_problems(root, text)`: the commit-rules piece's rules applied
  to a message after the commit was made, with the piece's settings in the repo at
  `root`; empty where the piece is not registered or is disabled. Every line of the
  message is judged, comment-prefixed or below a scissors line alike.
- `moxi_repo.api` also hands out `interpreter`, `resolve_project`,
  `ProjectUnavailable`, `resolve_repo` (a repo's paths from a path in any of its work
  trees), `NotARepo`, `comment_prefix` and `quote_arg`.
- `moxi_repo.api.status` and `git-hooks list --json` give each event's `command`, the text
  git runs for it as repo wrote it, so a caller reads no repo file format itself.
- New command `moxi repo rules [PATH]`: what a committer in a repo must know. It prints
  the trailers the repo refuses and the text its messages may not hold, from the
  commit-rules piece's settings, then the repo's own rule lines, then the commit-proof
  piece's `Commit-Check` line for what is staged in the work tree PATH is in. A repo with
  neither piece says it has no commit rules. It exits 0 on any repo.
- The commit-rules piece has a third setting, `rule`: the repo's own rules for a
  committer, free text, any number of values (`--set 'rule=TEXT'`). The piece checks none
  of them; `moxi repo rules` prints them.
- New piece `repo/commit-proof` (commit-msg, fail closed, order 20): it refuses a commit
  whose message lacks the `Commit-Check` line `moxi repo rules` printed for the tree being
  committed, or holds two, a malformed one or one for another tree or another repo. A
  commit the committer makes, one made during a rebase, cherry-pick or revert, and a
  clean merge pass without the line. Its setting `salt` is written when the piece is
  first registered in a repo; a `--set salt=` value that isn't 16 hex characters is
  refused. It is in no repo until you add it.
- New config key `commit_proof.everywhere` (bool, default false): `git-hooks add` and
  `refresh` register the commit-proof piece in each repo they touch that lacks it.
- `moxi_repo.api`: `rules(path)`; `everywhere()` takes a piece id; `EVERYWHERE` maps each
  of repo's own pieces to its config key; a `RULE_LINES` function is now called with the
  keywords `top` (the work tree asked about) and `enabled`. `moxi_repo.gitconf` gains
  `work_tree(path)`.

## 0.1.2 (2026-11-08)

- `moxi repo commit --wait` is now `--wait-s`, with no alias.
- Saved spec keys `min-interval` and `push-backoff` are now `min-interval-s` and
  `push-backoff-s`; the page and `--json` spec fields are `min_interval_s` and
  `push_backoff_s`. A saved spec that still has an old key is refused, naming the new
  one, until it is saved again.
- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi_repo.api.changes`: `staged` is now keyword-only;
  `moxi_repo.api.changes`: `range` is now `rev_range`; `moxi_repo.api.changes`:
  `timeout` is now `timeout_s`; `moxi_repo.api.commit`: `wait` is now `wait_s`;
  `moxi_repo.api.commit_saved`: `wait` is now `wait_s`; `moxi_repo.api.git`: `input` is
  now `stdin_data`; `moxi_repo.api.git`: `timeout` is now `timeout_s`;
  `moxi_repo.api.HookContext.git`: `input` is now `stdin_data`;
  `moxi_repo.api.HookContext.git`: `timeout` is now `timeout_s`;
  `moxi_repo.api.PrepareContext.git`: `input` is now `stdin_data`;
  `moxi_repo.api.PrepareContext.git`: `timeout` is now `timeout_s`;
  `moxi_repo.api.remove_spec`: `wait` is now `wait_s`; `moxi_repo.api.save_spec`: `wait`
  is now `wait_s`; `moxi_repo.api.Spec`: `min_interval` is now `min_interval_s`;
  `moxi_repo.api.Spec`: `push_backoff` is now `push_backoff_s`.

The first public release.

- repo needs moxi 0.1.6 or later.
- The package metadata gains the README as its long description, keywords and
  classifiers.
- The README installs from PyPI, says Linux is supported and macOS and Windows untested,
  and that the Windows git hook path has never been run. The README's links work on
  PyPI.
- New extra `projects`, for project keys.

## 0.1.1 (2026-11-07)

- The `ui` extra needs moxi-ui 0.2, where the page-server base now lives as
  `moxi_ui.loopback`.
