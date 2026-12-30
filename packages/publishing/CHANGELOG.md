# Changelog

## Unreleased

- The release workflow's `build` and `siblings` jobs each have 120 minutes, where they
  had 60, and `ci siblings` gives the suite 6000 s, where it gave 3600 s, so a package
  whose suite takes about an hour is no longer cut short. Run `moxi publishing
  workflows write` to take the new `release.yml`.
- Doctor warnings and failures say what is wrong in one sentence, and separate the
  instructions from the command. A remedy that needs a value of yours, or two steps in
  order, is in the words with no command to copy. The module has a short summary, and
  says its git hook pieces show on repo's Git hooks page.

- publishing's link with projects offers `mark_public(project, github)`: it marks a
  project's repo public as `moxi publishing enable PATH --github OWNER/REPO` does and
  gives back the lines that command prints. A repo left out of project add stays
  unmarked, with a line that says why and names the command.
- The two workflow files put uv in with setup-uv v10.4.2, which asks Astral's mirror for
  uv's version list before GitHub, so a job no longer fails because GitHub can't serve
  that list. The step now fails when it holds no checksum for the uv it downloads. Run
  `moxi publishing workflows write` to take the new files.
- Hook history records incomplete scans as `unchecked` or `unscannable`.
- The content, message, push and approval pieces name a declared reason for each
  refusal, which repo's git hooks' history keeps, and hand it no file and no line.

## 0.1.1 (2026-12-24)

- The push piece asks the address the push goes to which branches and tags it has, at each
  push. Having no tracking refs for the remote, as in a push to a bare URL, is no longer a
  refusal by itself; deleting a branch, moving one whose remote tip isn't here, and pushing
  a release tag still need a named remote you have fetched. The question may ask you to sign
  in a second time. An address that doesn't answer within 90 s refuses the push, unless
  every ref pushed moves on from a tip this repo holds. A long push is judged 200 commits at
  a time and says how far it is. With a moxi-repo that lacks `outgoing`, the push piece and
  push approval refuse, naming the command that updates it.
- The release workflow's build takes its build tools from `.github/build-constraints.txt`
  when the repo has it (`uv build --build-constraints FILE --require-hashes`), so each is
  the version the file names, checked against its hashes; without the file it builds as
  before and warns that the build tools aren't pinned. `ci siblings` builds the tagged
  tree's siblings with the same file. The README gives the one command that makes it.
  Run `moxi publishing workflows write` to take the new `release.yml`.
- The release workflow's `siblings` job runs the published-siblings test at each
  resolution in a job of its own, side by side (`ci siblings --resolution highest` and
  `--resolution lowest-direct`), where one job used to run both in turn within one
  60-minute limit. Neither stops the other when it fails, each has its own 60 minutes,
  and `verify` waits for both. A repo with the older `release.yml` keeps working as it
  is; the doctor says it differs from the template, and `moxi publishing workflows
  write` brings the new text.
- `ci notes` keeps the release notes within GitHub's limit on a release's text, where a
  long CHANGELOG section used to make the release job's `gh release create` fail: the
  section is cut after its last whole entry that fits and closed by a line linking the
  package's CHANGELOG at the tag (named without a link when no GitHub repo is known).
  The excused jobs and the siblings built from the tagged tree after it stay whole.
  Notes that fit print as before.

## 0.1.0 (2026-12-18)

- `ci siblings` installs an extra whose sibling is ready in the tagged tree at a
  `project.version` the index lacks, where it used to leave it out: it builds that
  sibling, and each member the sibling requires that meets the same test, from the
  checkout into a temporary folder (never the artifact folder) and installs each by its
  wheel at both resolutions. A sibling the index admits still comes from the index, a
  sibling that is not ready still leaves its extra out, and a required sibling with no
  published version still refuses. The siblings built are printed, added to the step
  summary in GitHub Actions, and listed by `ci notes` under
  `### Siblings tested from the tagged tree`; check 5's notes name them too. A
  requirement in an extra on the package itself is met by its own wheel.
- `[tool.moxi-publishing]` takes `excusable-systems`, the systems (`linux`, `macos`,
  `windows`) on which a tag may excuse a `full-jobs` job that did not pass. It defaults
  to none, which leaves the gate as it was; `check-job` is never excusable. Check 3
  refuses a value that is not a list of those names.
- Check 3 passes a `full-jobs` job that did not pass when the tag's message ends with an
  `Excused: JOB (REASON)` line naming it and its runner labels in GitHub's jobs list name
  exactly one system, one `excusable-systems` names. It never excuses `check-job`, a job
  still running, a job missing from the run, or a job whose labels name no system or
  more than one.
- `moxi publishing tag` takes `--excuse JOB=REASON`, repeatable, and writes an
  `Excused: JOB (REASON)` line for each after the CHANGELOG section of the tag's message.
  It makes no tag when its gate run would not take every excuse given, including one for
  a job that passed.
- Each excused job and its reason show in the gate's notes, in the step summary when
  `ci gate` runs in GitHub Actions, and under `### Excused jobs` after the CHANGELOG
  section that `ci notes` prints for the GitHub Release. `ci notes` takes `--github` and
  lists only the excuses the gate takes, so a job that went green on a rerun after
  tagging is not listed; the release workflow's build job reads the run's jobs for it.
- `bump` sets each released package's floors on the other packages it requires to the
  versions the run leaves in the tree, keeping ceilings; an extra's floor rises only when
  that package is in the run or released. It refuses a run that leaves out a package its
  `dependencies` need, directly or through others, with unreleased changes (no release tag
  at its version, a line under `## Unreleased`, or a file changed since its tag), and
  prints the command that takes them along; and a floor to set on a requirement written
  with a clause other than `>=` and `<`.
- `bump` takes the release version from the CHANGELOG: a version its newest dated
  heading names is raised by `--part`, and an undated one is released as it stands
  unless the raise is higher. It refuses a version below the newest dated one, a package
  the gate's check 4 would refuse, an empty `## Unreleased` section and a cycle in the
  run's `dependencies`, says when a dated version has no release tag here, and prints
  the order to tag the run in. It keeps the files' line endings.
- `tags` holds the readers a release and `moxi-dev check` share: `read_changelog`
  (the `## Unreleased` headings, the section under the first, the version headings
  above the newest dated one, and that dated heading), `requirement_floor` (a
  requirement's floor, and whether it has a clause other than `>=` and `<`),
  `release_commit` (the commit of a member's local release tag at a version) and
  `why_not_ready`, which the gate's check 4 now calls.
- The package metadata names Linux, macOS and Windows as the systems CI covers.
- The content and push pieces and `scan --from` read what they judge through repo's
  shared reader, `read_added`: a commit's or the index's added lines and new path names,
  and a commit's headers and message. They judge, mask, allow and refuse as before. A
  failed read is worded as before, naming the git command that failed. `content`'s
  `FileChange` and `parse_patch` are repo's, and its `DIFF_FLAGS` is gone.
The first version.

- The public flag in a repo's git config, and `moxi publishing enable`, `disable` and
  `list`.
- The message piece, `publishing/message`: drops the trailers a repo names, leaves those
  a later git hook reads, and refuses a message holding a credential, a private name or a
  provenance pointer.
- The content piece, `publishing/content`: refuses a commit that adds a credential, a
  private name or a provenance pointer, reading every added line and new path name as git
  stores it, with the allowlists of the index; a merge is judged by its own lines.
- The push piece, `publishing/push`: refuses a push that rewrites a branch, deletes
  `main`, a protected branch or one not merged, moves a release tag, moves another ref no
  `free-ref` pattern names, or creates more than one tag; and judges every commit and
  tag object new to the remote as a commit would have been judged. A passing push is
  logged.
- `moxi publishing scan`: a commit's whole tree and its path names, judged the same way;
  `--ci` without the private names; `--from REV` also reads each commit of the range
  whole (message and headers), and a tag named by `--rev` has its message and tagger
  read.
- The six provenance rules, each switched off through `provenance.rules`.
- Release tags, `<distribution>-v<version>`, read against the workspace members; the
  `[tool.moxi-publishing]` release settings (`not-ready`, `check-workflow`, `check-job`);
  and the tag gate's seven checks, run by `moxi publishing tag`, the push piece (which now
  lets a release tag be created when it passes) and `moxi publishing ci gate`.
- `moxi publishing tag`: the gate at main's tip, then the annotated release tag.
- `[tool.moxi-publishing]` may keep a `ready` list; then every member must be on exactly
  one of it and `not-ready`, and the gate counts one on neither or both as not ready.
- `moxi publishing ci siblings`: the release test from a fresh venv, at the newest and
  the lowest published siblings, with the site-packages check. A package whose `dev`
  group names `moxi-dev` gets it from the checkout without its requirements, so the
  test fence its conftest loads is there.
- `moxi publishing workflows write`: the public scan and release workflow files. The
  release workflow's upload job runs only pinned actions, never the repo's code; a
  verify job before it runs the gate with the build's files. A workflow file whose lines
  end CRLF (a Windows checkout with `core.autocrlf`) reads as its template, in `workflows
  write` and in the doctor, so it is not rewritten or warned on.
- On Windows the doctor's push-log row judges the log's folder by a write
  (`moxi.files.writable`): `os.access` there reads no access list, so a folder closed
  to the account read as writable. Needs moxi 0.1.11.
- The push piece shows no remote URL's secret in git's own words either: a git message
  it relays has the push URL's userinfo taken out wherever it stands when it holds a
  password or is an http(s) URL's token (Git for Windows names a file URL with a host as
  a local path, `//user:token@host/...`), and any scheme-and-userinfo prefix in it
  cleaned as a shown URL is, on every system. A bare login name such as ssh's `git` is
  left in the line, which taking out every `git` garbled.
- `moxi publishing github show` and `github apply`: the rulesets, secret scanning and
  `pypi` environment a public repo expects of GitHub, read with `gh` and printed field
  by field, or written. `moxi-main` requires the root `pyproject.toml`'s `check-job`
  from the GitHub Actions app, and both commands say what that asks of the CI workflow;
  the tag-creation ruleset is `moxi-tags-create`; a rule is compared with its
  parameters, not by type alone, and a rewrite keeps the ones publishing doesn't set.
- `moxi doctor publishing`: fails a hook command running another interpreter than the
  recorded one, and a later commit-msg hook while `drop-trailer` names `Commit-Check`;
  warns on an unset GitHub repo, a workflow file unlike its template, an empty private
  names list and a push log that can't be written.
- `moxi publishing bump`: the next version, the dated CHANGELOG heading, the README
  links and `uv lock`, left unstaged.
- `moxi publishing ci notes`: a tag's CHANGELOG section.
- Every setting carries page fields, which `moxi config publishing show --json` prints
  and the settings page draws: a plain label, a line, and on `provenance.rules` a
  can-hurt mark on taking a rule away. publishing needs moxi 0.1.11 or later, the
  first with the agent test push approval reads.
- The push piece's `standing-branch` setting (`ci/*`, say): a standing branch goes out
  only at the tip of the local branch its name names, may be forced, and is deleted
  whatever its tip; a push of only standing branches to the URL that reduces to
  `moxi-publishing.github` needs no word, while a malformed word still refuses it; the
  log names each ref's pattern; a bad pattern refuses every push, and `enable` refuses
  one. `moxi doctor publishing` fails a bad pattern or an unset GitHub repo beside one,
  and warns when no push URL of `origin` reduces to the GitHub repo.
- In a repo that sets `standing-branch`, a push of `main` to the URL that reduces to
  `moxi-publishing.github` passes only when GitHub has, at its new tip, a run of
  `check-workflow` from a push to a standing branch whose `check-job` passed in the run's
  latest attempt. A repo with no pattern, or a push to another URL, reads no CI.
- `[tool.moxi-publishing]` takes `full-jobs`, the jobs on other systems a release waits
  for: the tag gate's check 3 then passes only when, in the run from a push to main at
  the tag's commit where `check-job` passed, a job of exactly each name concluded
  `success` in the run's latest attempt. A name with no job, another conclusion, or a
  missing or empty `full-jobs` refuses, naming it; a job still running refuses with "wait
  for it"; each such job's conclusion goes in the gate's notes. `moxi publishing tag`,
  the push piece and `ci gate` all read it.
- The main-push and release-tag gates read GitHub's workflow runs and jobs in pages of
  at most 50, and refuse when any page cannot be read.
- `moxi publishing ci siblings` runs the suite with `MOXI_TEST_TIMED=hold`, over any value
  the job had, so a release's test run holds every timed test as the land check does;
  they run only in `moxi-dev timed`.
- Clean history, a repo's own choice apart from being public: `moxi publishing
  clean-history enable PATH` registers the message and content pieces, adds each key of
  the new `defaults.refused_trailers` setting (default `Round` and `Reconciles`) to repo's
  commit-rules piece, registering it where it isn't, and writes `moxi-publishing.clean`.
  `clean-history disable PATH` takes back only what enable added, and refuses in a public
  repo. The message and content pieces now run where the repo is marked clean or public,
  so a private clean repo drops `Claude-Session` too; registered with neither flag they
  refuse, naming both commands. `moxi doctor publishing` reads a clean repo's pieces.
- `moxi publishing enable` turns clean history on too, since a public repo always keeps
  it. `moxi publishing disable` removes the push piece and the public flag, and turns
  clean history off where enable turned it on (or the repo has no clean flag, as one
  enabled before clean history); a repo that kept a clean history before it was public
  keeps it.
- Push approval, a repo's own choice: `moxi publishing approval enable PATH --branch
  PATTERN...` registers the new pre-push piece `publishing/approval`, and `approval
  disable PATH` removes it. A push run inside an agent's session that creates, moves or
  deletes a branch a pattern names, or any tag, needs `MOXI_PUBLISHING_PUSH_WORD`
  matching `push.word_pattern`; a push from your own terminal or a Moxi unit needs none.
  It reads no public or clean flag. A passing push is logged in `pushes.jsonl` with the
  word and the agent's harness; where the push piece is enabled in the same repo, its own
  record logs the push instead, with the word and no harness.
- The push piece's `word-required` setting and `defaults.word_required` are retired: the
  word is push approval's. A repo whose push piece still holds `word-required = true` has
  every push refused, naming `moxi publishing approval enable PATH --branch ...` and
  `moxi publishing enable PATH --set word-required=`; `enable` takes only that clearing
  form, and a config file that still sets the default is read without it. A standing
  branch no longer has a word clause: approval guards it only where a pattern names it.
  `moxi publishing list` shows every repo with clean history, push approval or the
  public flag, each with those three choices (`public`, `clean`, `approval` in
  `--json`); `moxi doctor publishing` fails a leftover `word-required = true` and warns on
  any other leftover value.
- `moxi projects add` asks publishing's two questions for a new project whose root is in
  a git repo (or one `--create` makes): keep the history publishable (suggested yes,
  which runs clean-history enable), and ask for approval before agents push to some
  branches (suggested no; a yes asks which, and an empty answer turns nothing on).
  Without a terminal it asks nothing and names both commands. The settings
  `project_add.clean_history` and `project_add.push_approval` (`ask`, `yes` or `no`,
  default `ask`) and `project_add.approval_branches` answer for the machine: with `yes`
  or `no` the add asks nothing for that choice and applies it. publishing contributes
  through projects' `moxi.projects` group, interface 3, and its `projects` extra asks for
  moxi-projects 0.1.5 or later, the first that reads it.
- A repo can be left out of project add: `moxi publishing project-add disable PATH`
  writes `moxi-publishing.left-out = true` into its git config, and `project-add enable
  PATH` removes it. A project add in a left-out repo turns neither clean history nor push
  approval on, whatever the answer or the `project_add.*` preset, and says so with the
  command that turns each on by hand. `moxi publishing list` shows the mark (`left_out` in
  `--json`) and `moxi doctor publishing` gives it an `ok` row.
- A full scan when the private names change. The push piece reads only what a push makes
  public for the first time, so a name added to secrets' list later would stay unseen in a
  file already public. Now, once a push passes its other checks, the piece compares
  secrets' `names_fingerprint()` with each pushed branch's record in the repo's git
  config (`moxi-publishing.<branch>.names-scanned`), the fingerprint that branch's last
  passing whole-tree scan used. For each branch the push creates or moves whose record
  differs, or which has none, it scans the whole tree at the new tip, as `moxi
  publishing scan` does; the record is per branch, since a push scans only the branches
  it carries. A hit refuses the push, naming each
  hit and the ways on (take the text out in a new commit, or allow it), and records
  nothing, so the next push scans again; when every tree passes, the fingerprint is
  recorded for each branch scanned. A push that only deletes, or only pushes tags, scans
  no whole tree, and a branch it deletes has its record dropped. The
  record holds no name. `moxi publishing list` (`full_scan_owed` in `--json`) and `moxi
  doctor publishing` (an `ok` row, `repo <root> full scan`) show a public repo whose next
  push owes the full scan, reading only the records of branches the repo still has, as
  its own or as a remote's, so the old record of a branch deleted outside a push no
  longer keeps the scan owed once the branch is gone from both. publishing needs
  moxi-secrets 0.1.1, the first with `names_fingerprint()`.
- The site check `moxi publishing ci siblings` runs declares its names variable,
  `MOXI_PUBLISHING_SITE_CHECK_NAMES`, in `RUN_INPUT_ENV`, so a test kit that clears an
  agent session's variables when a run starts keeps it and the check reads the wheel's
  names.
- A merge can leave a CHANGELOG heading twice. `moxi publishing bump` refuses, changing
  nothing, a CHANGELOG with more than one `## Unreleased` heading, naming their lines,
  and the tag gate's check 2 refuses one with a second heading for the release's
  version, since the notes would carry only the first.
- The `session-link` rule also refuses the session and share URLs of the other
  harnesses: a Codex cloud task, a Grok share (on `grok.com` or a host under it, Grok's
  web app among them) and an OpenCode share. A host's other pages still pass. Muse has
  no such URL.
