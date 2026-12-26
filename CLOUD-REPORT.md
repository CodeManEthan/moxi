effort: high

# Gate reasons for the git hooks' history: notes and publishing

Built as specified. No point of the design was left as the code has it, and nothing needed
a change outside packages/notes and packages/publishing.

- Start commit: 14161303d8e6ed17fb0333ad87c1dcaacc59b836 (merge "start-cost-previews-machines").
  None of this work was in the start commit: none of the six declarations had `reasons`, and
  no refusal passed `reason`, `file` or `history_line`.
- Branch: claude/cloud-rhh-b3-gate-reasons. There is one build commit, then this report.

## What was built, file by file

- `packages/notes/src/moxi_notes/gitpieces.py`: `SECRET_GATE` declares `config`, `leave-out`,
  `secret`, `set-unavailable` and `unreadable`. `PUSH_GATE` declares `config`, `no-answer`,
  `repo-too-old`, `secret`, `set-unavailable` and `unreadable`. The module still imports
  nothing.
- `packages/notes/src/moxi_notes/gates.py`:
  - `_Refusal` takes a required keyword `reason`. Every raise passes one, and both
    `except _Refusal` sites pass `reason=exc.reason` on to `Outcome.refuse`.
  - Every `Outcome.refuse` names its reason.
  - New `_name_safe(path, findings)`: a name is unsafe when a finding spans the whole text
    (a path-only rule's) or when a strict secrets scan of the name finds a credential or a
    private name. A scan that fails also reads as unsafe.
  - New `_kept(found)`: builds `history_line` (`<file> adds a <rule>`, plus `, and N more`)
    and `file` (only when there is exactly one file) for the first finding, in the order
    `_lines` prints them.
  - `pre_push` hands `_kept` over only when every finding is in the content of one file:
    no identity lines, no message or name lines, and the path is not among the names that
    hold a credential (`shown`).
  - The module docstring says all this.
- `packages/notes/src/moxi_notes/judge.py` (a source file the design didn't foresee): `Finding`
  gets `whole`, which says the hit spans the whole text scanned, as a path-only rule's hit
  does. It is `compare=False, repr=False`, so equality, hashing and repr are unchanged.
  `of_hit(hit, size=None)` sets it, and `judge.scan` passes the text's length. It is needed
  because the gate must tell a finding of a file's name from one of its content, and
  `Finding` had dropped the hit's span.
- `packages/publishing/src/moxi_publishing/content.py`:
  - `CONTENT` declares `credential`, `no-flag`, `path-name`, `private-name`, `provenance`
    and `unscannable`.
  - `judge` now goes through a private `_judge_reasons`, which pairs each printed line with
    its key, taken from the hit itself (its secrets set, a provenance rule, a path-name
    hit). `judge`'s output is unchanged.
  - `pre_commit` names the first line's key, or `unscannable`.
- `packages/publishing/src/moxi_publishing/message.py`:
  - `MESSAGE` declares `credential`, `no-flag`, `private-name`, `provenance` and
    `unchecked`.
  - `Judged` gets a `reasons` slot, one key per refusal in the same order. It is optional
    in `__init__` and defaults to empty.
  - `no_flag` refuses with `reason="no-flag"`.
  - `commit_msg` names `judged.reasons[0]` or `unchecked`.
- `packages/publishing/src/moxi_publishing/push.py`:
  - `PUSH` declares 22 keys (see the table).
  - `_Reader` gets `keys` and `add(key, lines)`. Every place that appended to `reasons` now
    calls `add` with the reason's key and the same printed lines, so `reasons` is the same
    list of lines as before.
  - `pre_push` names `push.keys[0]`, `repo-too-old`, `unchecked` or `log`.
  - `older_repo`'s docstring names the key its callers use.
- `packages/publishing/src/moxi_publishing/approval.py`:
  - `APPROVAL` declares `log`, `no-word`, `repo-too-old`, `unchecked` and `word-pattern`.
  - `judge` is unchanged in behaviour. It now returns the lines of a private
    `_judge_reason`, which also gives the key.
  - `pre_push` names a reason on every refusal.
- READMEs: one paragraph in each, where the gates or pieces are described (notes: end of
  "What a hit does"; publishing: "The public flag"). Each says what the history keeps of a
  refusal and what it never holds.
- CHANGELOGs: one bullet in each, under `## Unreleased`.
- Tests: `packages/notes/tests/test_gate_history.py` and
  `packages/publishing/tests/test_piece_history.py` (new; see below).

No printed line changed. A script compared every string literal of the five changed
modules at the start commit and now (adjacent literals joined, docstrings left out): none is
gone or changed, and the new ones are only reason keys, sentences and history wording. No
gate refuses or passes differently, and no fail policy, order or setting changed. No gate
makes a new git call.

## Tests added, and what each proves

All of them run through real git and repo's runner, and read every file under
`<git common dir>/moxi-repo/hook-history/` as bytes. Planted credentials come from
`token(seed)`, built at run time. "Absent" means that neither the text nor any run of six of
its characters is in the folder.

`packages/notes/tests/test_gate_history.py` (skipped on win32, like test_gates.py):

- `test_one_file_with_a_secret_keeps_the_reason_the_file_and_the_rule`: one staged file
  with a secret gives `secret`, `file: plan.md` and `line: plan.md adds a
  credentials/github-pat`. The secret and the commit message's words are absent.
- `test_two_files_keep_the_first_ones_line_and_no_file`: `secret`, no file, and
  `a.md adds a credentials/github-pat, and 1 more`.
- `test_a_finding_of_a_files_name_keeps_the_reason_alone`: a `.p12` file (a path-only rule)
  gives the reason alone.
- `test_a_credential_in_the_name_of_a_file_with_a_secret_keeps_the_reason_alone`: the reason
  alone, and both the name's token and the content's token are absent.
- `test_a_private_name_of_the_persons_own_list_is_never_kept`: a private name in a file's
  name and content gives the reason alone. As the only match in a safely named file, it
  gives `plain.md adds a private-names/private-name`. The name is absent.
- `test_a_refusal_under_redact_keeps_the_file_and_the_rule`: the redact refusal keeps the
  file; the secret is absent.
- `test_a_set_that_cant_run_names_its_reason`: `set-unavailable`, alone.
- `test_a_push_of_one_files_secret_keeps_the_file_and_the_rule`: the push gate keeps the
  file and the rule.
- `test_a_push_keeps_the_reason_alone_for_a_message_a_name_and_an_author`: five pushes (a
  credential in a message, in a new name, in the name of a file with a secret, a private
  author, a private file name) each keep the reason alone. Every token, the private name and
  the message's words are absent.
- `test_every_refusal_names_a_declared_reason_and_every_reason_is_used`: reads gates.py's
  syntax tree. It asserts:
  - every `refuse(...)` and `_Refusal(...)` passes `reason`;
  - the one computed reason is `exc.reason`;
  - per gate (each function mapped to the gate or gates it refuses for), the constants used
    equal the declared keys exactly.
  A new refusal without a reason, an undeclared key, or a declared key nothing uses fails it.
- `test_moxi_repo_takes_both_declarations`: `moxi_repo.api.available()`, which runs
  `pieces.check` on every installed declaration, takes both with their reasons.

`packages/publishing/tests/test_piece_history.py`:

- Content: a credential in content, one in a file's name, and one in the commit message
  give `credential` and `path-name`, each alone. Every token and the message's words are
  absent. A provenance text gives `provenance`, alone, and the pointer is absent. A private
  name from the person's own list, in a file's name and as the only match in a file, gives
  `path-name` and `private-name`, and the name is absent. With no flag the reason is
  `no-flag`.
- Message (parametrized: credential, provenance, private name): each gives its reason alone,
  and the token, pointer, name and words are absent. With no flag the reason is `no-flag`.
- Push:
  - a credential in content, in a file's name and in a message gives `content`, `content`
    and `message`, each alone, and all are absent;
  - a private name in a file and in a branch name gives `content` and `ref-name`, and the
    name is absent;
  - a forced rewrite gives `rewrite`.
- Approval: an agent's push with no word gives `no-word`. A word that holds a token and
  fails the pattern gives `word-pattern`. Each is the reason alone. The word, the pushed
  commit's file name, its content and its message words are absent.
- `test_every_refusal_names_a_declared_reason_and_every_reason_is_used` (per piece): reads
  each module's syntax tree.
  - Every `refuse(...)` passes `reason`.
  - Computed reasons are pinned (`refused[0][0]`, `judged.reasons[0]`, `push.keys[0]`,
    `reason`).
  - The keys a computed reason can carry are read from their producers: the push piece's
    `add(...)` first arguments, and the key-shaped strings in content's
    `_judge_reasons`/`_secret_reason`, message's `judge` and approval's `_judge_reason`.
  - Constants, producers and `no-flag` (where the module calls `no_flag`) together must
    equal the declared keys exactly.
- `test_no_flag_names_its_shared_reason`: `no_flag` names only `no-flag`, and content,
  message and push declare it.
- `test_moxi_repo_takes_every_declaration`: `moxi_repo.api.available()` takes all four,
  with their reasons.

No existing test changed, and no test's claim changed. The tests that read the printed
lines are untouched and green.

## Suites run (from each package's folder, `uv run --locked --all-packages pytest`, umask 022, as a non-root user)

| run | result | wall |
|---|---|---|
| notes tests/test_gates.py at the start commit (baseline) | 60 passed, 1 skipped | 9 s |
| notes, changed and related files (test_gates, test_gate_history, test_sets, test_filter, test_prepare, test_scan), -n 4 | 124 passed, 1 skipped | 181 s |
| publishing, changed and related files (test_piece_history, test_content, test_message, test_push, test_approval, test_scan, test_reader_equivalence, test_standing), -n 4 | 806 passed, 1 skipped | 29 s |
| notes whole suite, part 1 of 3, -n 4 | 300 passed | 13 s |
| notes whole suite, part 2 of 3, -n 4 | 390 passed, 2 skipped | 21 s |
| notes whole suite, part 3 of 3, -n 4 | 347 passed, 6 skipped, 1 failed (see below) | 176 s |
| publishing whole suite, part 1 of 3, -n 4 | 272 passed | 16 s |
| publishing whole suite, part 2 of 3, -n 4 | 181 passed, 1 skipped | 21 s |
| publishing whole suite, part 3 of 3, -n 4 | 905 passed | 20 s |

Neither package has browser test files.

Five runs under -n 2 of the two new files, which wait on git processes:
- notes test_gate_history.py: 11 passed in each of the 5 runs (3 to 5 s each);
- publishing test_piece_history.py: 18 passed in each of the 5 runs (3 to 7 s each).

## Failures

- `packages/notes/tests/test_listener.py::test_the_start_line_costs_under_its_budget_at_the_95th_percentile`:
  the 95th-percentile cost was 0.053 s against a 0.05 s budget. It fails the same way at the
  start commit, with my changes stashed (`1 failed, 29 passed`). It times turns' start line
  and does not touch the gates. I judge it to come from this sandbox's speed.
- `moxi-dev check --only lint`: fails only on the known deptry `_wmi` finding in
  packages/moxi-dev/tests/test_kit.py. notes and publishing pass. At first the lint flagged
  my tests for importing `moxi_repo.pieces`; they now go through `moxi_repo.api.available()`.
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine,
  times, reads and starts all pass).

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 14161303d8e6ed17fb0333ad87c1dcaacc59b836 .`:
exit 0 with no finding lines, run after both commits and again after this report was
amended (see the last section).

## The table for a leak check

"File" and "line" mean `Outcome.refuse`'s `file` and `history_line`. repo keeps `file` only
when the git hook's index holds that exact path, and cuts a line at 200 characters.

### notes/secret-gate (`gates.pre_commit`, `_leave_out`, the shared `_setup`, `_judge`)

| refusal | key | sentence | file | line | what keeps them safe |
|---|---|---|---|---|---|
| notes' config can't be read (`_setup`) | `config` | notes' config can't be read | no | no | reason only |
| a set can't run (`_judge`) | `set-unavailable` | a set notes judges with can't run | no | no | reason only |
| files could not be judged (`_judge`, GitError) | `unreadable` | the staged files could not be read or judged | no | no | reason only |
| staged files could not be read (both reads in `pre_commit`) | `unreadable` | same | no | no | reason only |
| a commit by repo's committer holds a secret | `secret` | a staged file holds a secret | when exactly one file and its name is safe | when the first file's name is safe | `_kept`, below |
| a commit that concludes a merge, rebase step, cherry-pick or revert | `secret` | same | same | same | `_kept` |
| `action = redact` | `secret` | same | same | same | `_kept` |
| every staged file holds a secret (both places in `_leave_out`) | `secret` | same | same | same | `_kept` |
| the unstage failed (GitError) | `leave-out` | a staged file holds a secret and could not be left out | no | no | reason only |
| a path is still staged after the unstage | `leave-out` | same | no | no | reason only |

`_kept` writes the line only from fixed words, the first file's path and the first finding's
`rule`, never `Finding.words()` or `note`, and never a match. The rule is
`<set>/<rule id>`:
- credentials and broad: rule ids from secrets' shipped `sets.json`;
- private-names: `private-name` or `private-email`, fixed in secrets' code;
- personal-data: three ids fixed in code;
- notes' own: `notes/too-large`.

No rule id comes from a person's list. A set outside `_FIXED_RULES` would make the line
`adds a secret`. The path stands in `file` and `line` only when `_name_safe` holds:
- no finding spans the whole text (`Finding.whole`, which a path-only rule gives);
- a strict scan of the name with `credentials` and `private-names` finds nothing. The scan
  is strict, so the private names' `allowed` entries and the author's name cut nothing,
  and it runs whatever `sets` says.

A scan that raises reads as unsafe.

### notes/push-gate (`gates.pre_push`, `_pushed`, `_judge_pushed`, the shared `_setup`, `_judge`)

| refusal | key | sentence | file | line | what keeps them safe |
|---|---|---|---|---|---|
| notes' config can't be read | `config` | notes' config can't be read | no | no | reason only |
| moxi-repo without `in_parts` | `repo-too-old` | the moxi-repo here is too old for the push gate | no | no | reason only |
| the push address did not answer | `no-answer` | the push address did not answer when asked what it has | no | no | reason only; the printed text carries git's words, so none is handed over |
| the commits to push could not be read (`_pushed`, `log_encoding`, each part's read) | `unreadable` | the commits to push could not be read or judged | no | no | reason only |
| files could not be judged (`_judge`) | `unreadable` | same | no | no | reason only |
| a set can't run (`_judge`, identity and message scans) | `set-unavailable` | a set notes judges with can't run | no | no | reason only |
| the push would carry a secret | `secret` | the push would carry a secret | only when every finding is in one file's content and the name is safe | same | `kept` is `_kept(found)` only when `len(found) == 1`, there are no identity lines and no message or name lines, and the path is not in `shown`; otherwise `{}`. `_kept` then applies `_name_safe` as above |

### publishing/content (`content.pre_commit`)

| refusal | key | sentence | file | line | what keeps them safe |
|---|---|---|---|---|---|
| registered without the clean or public flag (`no_flag`) | `no-flag` | the repo is marked neither clean nor public | no | no | reason only |
| what the commit adds can't be scanned | `unscannable` | what the commit adds could not be scanned | no | no | reason only |
| a credential in an added line | `credential` | an added line holds a credential | no | no | reason only; the key comes from the hit's set in `_judge_reasons`, not from the printed line |
| a private name in an added line | `private-name` | an added line holds a private name | no | no | same |
| a provenance text in an added line | `provenance` | an added line holds a provenance pointer | no | no | same |
| a credential, private name or provenance text in a new path's name | `path-name` | a new file's name holds a credential, a private name or a provenance pointer | no | no | same |

### publishing/message (`message.commit_msg`)

| refusal | key | sentence | file | line | what keeps them safe |
|---|---|---|---|---|---|
| registered without the clean or public flag (`no_flag`) | `no-flag` | the repo is marked neither clean nor public | no | no | reason only |
| the message can't be checked | `unchecked` | the message could not be checked | no | no | reason only |
| a credential in a line | `credential` | a line of the message holds a credential | no | no | reason only; the key comes from the hit's set, kept in `Judged.reasons` |
| a private name in a line | `private-name` | a line of the message holds a private name | no | no | same |
| a provenance text in a line | `provenance` | a line of the message holds a provenance pointer | no | no | same |

### publishing/push (`push.pre_push`, `_Push`)

None of these hands over a file or a line. The key is set where the reason is added
(`_Reader.add`), never read back from the printed text.

| refusal | key | sentence |
|---|---|---|
| not marked public (`no_flag`) | `no-flag` | the repo isn't marked public |
| `older_repo` | `repo-too-old` | the moxi-repo here is too old for the push piece |
| the push can't be checked (any exception) | `unchecked` | the push could not be checked |
| the push log can't be written | `log` | the push log can't be written |
| a bad `standing-branch` value | `standing-setting` | the standing-branch setting holds a value that is not a good pattern |
| the retired `word-required` holds true | `word-required` | the retired word-required setting still holds true |
| a credential or private name in a pushed ref's name | `ref-name` | a pushed ref's name holds a credential or a private name |
| a ref that would point at a non-commit | `not-a-commit` | a pushed ref would point at something other than a commit |
| a release tag moved or deleted; shaped like one but not one; the tag gate's refusals | `release-tag` | a release tag would be moved, deleted, or created without passing the tag gate |
| a ref outside branches that `free-ref` doesn't name | `free-ref` | the push moves a ref outside branches that free-ref doesn't name |
| more than one tag created | `tags` | the push creates more than one tag |
| a standing branch pushed as a tag object, or not at its local tip | `standing-branch` | a standing branch goes out only at the tip of its local branch |
| `main` or a protected branch deleted; an unmerged branch deleted | `deleted` | the push would delete a branch that may not be deleted |
| can't tell whether merged; the remote's tip isn't here | `fetch-first` | the remote's tip isn't here, so the push can't be judged |
| a public branch rewritten | `rewrite` | the push would rewrite a public branch |
| `main` without a passing check on a standing branch (`main_ci`) | `main-ci` | main moves only to a commit whose check passed on a standing branch |
| the address didn't answer; also the trailing "…so commits it may already have were checked too" line | `no-answer` | the push address did not answer when asked what it has |
| a header (author, committer, mergetag, a tag's headers) holds a hit | `header` | a pushed commit's or tag's header holds a credential or a private name |
| a commit's or tag's message holds a hit, or breaks commit-rules | `message` | a pushed commit's or tag's message can't be published |
| a `drop-trailer`/`pass-trailer` key still in an own commit's message | `trailer` | a pushed commit still has a trailer a commit-msg hook removes |
| a commit's added lines or new names hold what `content.judge` refuses | `content` | a pushed commit adds what a commit would have refused |
| a whole tree, scanned after the private names changed, holds a hit | `whole-tree` | a branch's whole tree holds what the private names now refuse |

### publishing/approval (`approval.pre_push`)

None of these hands over a file or a line, and the word is never handed over.

| refusal | key | sentence |
|---|---|---|
| the approval can't be checked | `unchecked` | the push's approval could not be checked |
| an agent's guarded push with no word | `no-word` | an agent's push moves a guarded ref without the word |
| the word doesn't match `push.word_pattern` | `word-pattern` | the push's word doesn't match push.word_pattern |
| `older_repo` | `repo-too-old` | the moxi-repo here is too old for push approval |
| the push log can't be written | `log` | the push log can't be written |

## Choices

All are minor, and none forecloses anything later.

- How a finding of a file's name is told apart in the pre-commit gate: the gate scans
  content at the file's path, and the one way a name produces a finding there is a path-only
  rule (at this commit, `credentials/pkcs12-file`), whose hit spans the whole text. `Finding`
  dropped the span, so `judge.py` now keeps one flag, `whole`, which takes no part in
  comparing findings. A note that is wholly one secret, with nothing else in it, also reads
  as `whole` and keeps the reason alone. That is the safe side.
- Whether a file's name is safe: a strict scan of the name with `credentials` and
  `private-names`, whatever the `sets` setting says. Without it, a private name in the name
  of a file whose content holds a credential would reach the history, and the design's
  private-name test asks that it never does. The scan is no git call. It runs only on a
  refusal with findings, over a few characters. Where RE2 is missing, the credentials part
  uses secrets' fallback worker, which the gate's own content scan has already started.
- The rule's name as the "kind": at this commit no set takes a rule name from a person's
  list (private-names gives only `private-name` and `private-email`), so the kind is always
  kept. The guard `_FIXED_RULES` writes `secret` for any other set.
- "Several problems" counts findings, as `_lines` prints them, so one file with two
  findings gives the file and `..., and 1 more`.
- Leave-out failures (`leave-out`) and every read or setup failure give the reason alone.
- Content and message keys: one key per kind that `judge` can tell apart without reading
  its lines (the hit's secrets set, a provenance rule, a path name). The content piece puts
  every kind of hit in a path's name under `path-name`.
- The push piece's `reasons` stays the list of printed lines. Beside it, `keys` holds one
  key per line, filled by `_Reader.add` where each reason is appended. That is the smallest
  change that tells every reason apart. It needed no line of `reasons` read back. The
  trailing "so commits it may already have were checked too" line can never come first, so
  it shares `no-answer` rather than having a key nothing would use.
- Push and approval hand over the reason alone. I wrote no history line of my own.
- `judge_reasons` and `judge_reason` stay private (`_judge_reasons` in content,
  `_judge_reason` in approval). `content.judge`, `approval.judge` and `message.Judged`'s
  existing fields are unchanged, so no interface set grew. `message.Judged` takes an
  optional `reasons`.
- The tests sit in two new files beside the named ones, since each needs its own history
  readers and syntax-tree check. The design said "or a new file beside them where that
  reads better".
- The lint's import contract forbids tests importing `moxi_repo.pieces`. So the tests check
  the declarations through `moxi_repo.api.available()`, which runs repo's `pieces.check`
  on every installed declaration.

## For the lead before the local checks

- Deploy steps: none. There is no config, setting or store migration.
- An older moxi-repo: these pieces now call `Outcome.refuse(..., reason=...)`. A moxi-repo
  older than the workspace's (one whose `refuse` has no keywords) would raise TypeError
  there, so a closed piece would break, and its refusal would print the runner's break line
  in place of the piece's lines. As instructed, I left both requirement floors alone and
  added no code that probes for the keywords. The release has to raise the floors of
  moxi-notes and moxi-publishing on moxi-repo.
- The listener timing test above fails here at the start commit too.

## Owed (open)

- `packages/notes/tests/test_gate_history.py` on Windows and macOS. On win32 it is skipped,
  as test_gates.py is ("git hooks through POSIX sh; the Windows run is owed").
- `packages/publishing/tests/test_piece_history.py` on Windows and macOS.

Neither file uses a colon in a file's name, a bare `sh` or a mode bit.

## Scan result

- The scan over the build commit, the report commit and the tree: exit 0, no output past
  uv's build lines. It ran again on the amended report commit: exit 0.
- My own read of `git diff 14161303d8e6..HEAD` and both commit messages: no home path,
  machine name, user name, token, key or session link.
