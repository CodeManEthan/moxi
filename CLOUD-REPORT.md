# Cloud report: a cloud copy placed in its repository's checkout

effort: high

## Start

Branched `claude/cloud-ct-b3-catch-up` from `d9d50992150a050e78ae90937f3db92fa0d005f1`
(Merge branch 'acp-sessions-copilot', 2026-12-24). Nothing of this stage was in the
start commit: no `folder` key, no checkout look, `entrypoint` kept on stored lines, and
memory's `UNLABELLED` held Cowork and the cloud store. All of it is built here.

Build commit: one commit, 18 files: 13 without tests, 5 test files.

## What was built, file by file

sessions (`packages/sessions`)

- `src/moxi_sessions/cloudcheckout.py` (new): `Finder`, the looks of one run. Per folder
  once, `git rev-parse --path-format=absolute --show-toplevel --git-common-dir` (the main
  work tree is the parent of a common dir named `.git`, else the top; an answer that
  isn't two absolute paths passes the folder over), then `git config --get
  remote.origin.url` read with `moxi.github.repo_of_remote(url, resolve_alias=True)`,
  each URL once in the run, compared case-free. Both through `moxi.git.run` with the
  pull's git and environment, `grace_s=0.2`, 3 s a call cut to what is left of the 20 s
  look on the monotonic clock. The look makes no stat/isdir/realpath of its own on a
  candidate; paths compare as `normcase(normpath(...))` text. The pull folder (as text,
  and its realpath, which is sessions' own folder) is never a checkout. Order: the
  folders the repository's entries hold (git's "no" goes on, no answer ends the look),
  then projects' roots (`list_projects()` at interface 2, by the number `pagehandlers`
  names; absent or raising goes on), then the local sessions' folders (live entries of a
  `Catalog`'s gather and heads, newest first, each once, absolute only, listed once a run
  and only when needed), those with a part named as the repository first; the first
  whose main work tree has the repository's name wins at once, else the checkout of the
  newest session. Spelling: kept as given (trailing separators off, a root whole) when
  the folder asked is the main work tree, else `os.path.normpath` of git's answer.
- `src/moxi_sessions/cloudmerge.py`: `as_stored` also drops `entrypoint`; new `bare`
  (both keys off, for the merge's compare) and `placed` (both off, then `cwd` set last
  when there is a folder); module text.
- `src/moxi_sessions/cloudpull.py`: `_store` merges `bare` stored lines with the pulled
  ones and writes `placed(result, folder)` against the lines as on disk, so an unchanged
  pull writes nothing; `pull_locked`/`_teleport`/`_judge` carry the entry's folder.
  New `place_copies` (never raises; one warning naming keys and the exception's type,
  never a folder or text), `_look` (due: an entry of the repository without `folder`, or
  the newest `folder_looked_at` 24 h old; within the day only the kept folders, for the
  entries without the key, which get the found folder or `""` and the repository's stamp
  as it stands), `_write_place` (pull lock, entry read again, copy written whole where it
  differs, then the two keys through `cloud.change`; a failed write logs one line and
  writes no key), `changed_ids`, `LOOK_EVERY_S`. `run_due` looks after the pulls and
  `remove_old` (also when one of its pulls stopped copying; nothing new while copying was
  stopped before it began), `cloud_pull(session)` after its pull; `tell_stored` takes the
  ids of both, each once. Module text.
- `src/moxi_sessions/cloudtook.py`: `pull_previous` looks and tells as a hand pull does;
  module text.
- `src/moxi_sessions/cloud.py`: module text for `folder` and `folder_looked_at` and what
  an entry without `folder` means; `new_entry` unchanged.
- `src/moxi_sessions/lists.py`: the "Cloud copies" paragraph of the module text (a copy's
  `folder` and why it lists as a person's session). No code change.
- `src/moxi_sessions/module.py`: `OPTIONAL["projects"]`; `pyproject.toml`: the comment
  over the `projects` extra. No version or floor changed.
- `README.md`: "Cloud sessions" gains "The copy's folder" (where, in what order, how
  often, the bounds, what `cwd` means, when there is none, that a copy reads as a
  person's); "Privacy" gains the export road and the folder in the list; "Reading it" and
  interface 18's paragraph mention the folder keys and the one tell.
- `CHANGELOG.md`: one bullet at the top of Unreleased; it says sessions needs the core
  version that has `moxi.github`.

memory (`packages/memory`)

- `src/moxi_memory/ingest.py`: `UNLABELLED = (roots.COWORK,)`. `label_for`: for a session
  held in `roots.CLOUD` whose cwd exists (`labels.cwd_exists`), the label is
  `project_label(cwd)`, and `table.relabel` is called only when the stored row's label
  differs; otherwise the local rule. `_write`: rows and tails are also replaced when the
  label differs, both lines are `held_in` `cloud` and the session id is the same. Module
  text (session table paragraph and the replace rule).
- `src/moxi_memory/table.py`: module text.
- `README.md`: the cloud paragraph under how the index is kept, and the export's
  "Which sessions". `CHANGELOG.md`: one bullet.

## Tests added or changed, and what each proves

Files to run on Windows and macOS: `packages/sessions/tests/test_cloud_checkout.py`
(new), `packages/sessions/tests/test_cloud_merge.py`, `packages/sessions/tests/test_cloud_pull.py`,
`packages/memory/tests/test_cloud_memory.py` (memory's whole file skips on Windows, as before).

`test_cloud_checkout.py` (fake `claude` of `cloud_kit`, real git repositories in the test
folder, origins only written; projects stood in for at `moxi.modules.load`; the hearers
of `moxi.sessions.stored` recorded; listings counted):

- first pull placed in a projects root over a named clone; every line has `cwd` last and
  no `entrypoint`; no listing made.
- a local session's folder, a subfolder and a linked worktree give the main work tree.
- origins: https in another case, short SSH, `ssh.github.com:443`, an SSH alias with a
  fake `ssh` (asked once for two folders with the same URL).
- not another owner's repository, not another host's, never the pull folder (which does
  carry the session's origin); a session whose repo is on another host is not looked for
  (`""`, no stamp, no listing, `entrypoint` still off).
- a folder named as the repository over a newer clone; else the newest session's
  checkout, with projects absent, raising, or holding none.
- spelling kept as given / git's answer for a subfolder; a Windows-only test of
  `c:\...` against git's `C:/...` (skipped here).
- bounds: a hanging git costs its bound and the next candidate is found; with the look
  used up (made 3 s, a call 2 s) the asked order is kept folder, projects root, then the
  local folders, the later ones unasked, and the pull lock is taken meanwhile.
- how often: two sessions of one repository make one listing, a second run within the
  day none, one after the day another, and a confirmed folder asks nothing more the next
  day; a new session of a placed repository gets the folder with no listing and the
  repository's stamp.
- lines: `cwd` on every line after a first pull, an append and a merge that rewrites;
  neither key decides which version stays; an unchanged pull leaves the bytes, the mtime
  and the hearers alone.
- a copy from before (with `entrypoint`, no key) is rewritten once and not at the next
  run, with a repository and without.
- a folder found late for a `settled` copy: rewritten, no `claude` started, hearers told
  once; a pull and its look tell once.
- a gone folder stays until another checkout is found, then moves; one git doesn't
  answer for stays, ends the look (no listing) and is stamped; a session removed during
  the look is not written again; a write that fails leaves copy and entry, logs the key
  and no folder, and the next run does it; a look that raises never fails the pull.
- the placed copy is in `sessions_list`'s recent group with its prompt and folder, has
  no resume command, and is in its project's week and recent (`fold_projects`).

`test_cloud_memory.py`: a placed copy has its project's label, `search --project` finds
it, `table.project_sessions` lists it and an export of the root takes it, beside an
unplaced copy as today; a copy first stored unlabelled gets its label on rows and tails
once rewritten with a `cwd`; a changed folder moves the label on row, rows and tails,
while a local session keeps its first label, a hand copy's shared lines keep their
session and label, and a walk over the unchanged copy leaves `written` alone.

Changed: `test_cloud_merge.py`'s kept-line test (now also loses `entrypoint`) and
`test_cloud_pull.py`'s store test (no pull `cwd`, no `entrypoint`).

### Red at the start commit (the start's `src` checked out under these tests)

32 failed in sessions, 3 in memory; the Windows-only test was skipped on Linux and not
run red. The first failing line of each:

- `tests/test_cloud_checkout.py:197` test_a_first_pull_places_the_copy_in_a_projects_root_over_every_other_checkout: KeyError: 'folder'
- `tests/test_cloud_checkout.py:219` test_a_local_sessions_dir_stands_for_its_main_work_tree: KeyError: 'folder'
- `tests/test_cloud_checkout.py:260` test_an_origin_in_every_form_and_case_names_the_repository: KeyError: 'folder'
- `tests/test_cloud_checkout.py:278` test_another_owners_repository_another_host_and_the_pull_dir_are_no_checkout: KeyError: 'folder'
- `tests/test_cloud_checkout.py:289` test_a_repository_on_another_host_is_not_looked_for: KeyError: 'folder'
- `tests/test_cloud_checkout.py:304` test_a_dir_with_the_repositorys_name_wins_over_a_newer_clone: KeyError: 'folder'
- `tests/test_cloud_checkout.py:321` test_else_the_newest_sessions_checkout_wins_whatever_projects_does: KeyError: 'folder'
- `tests/test_cloud_checkout.py:330` test_the_dir_asked_is_kept_as_given_and_another_takes_gits_answer: AttributeError: 'NoneType' object has no attribute 'Finder'
- `tests/test_cloud_checkout.py:390` test_a_git_that_hangs_costs_its_bound_and_the_look_goes_on: AttributeError: None has no attribute 'GIT_WAIT_S'
- `tests/test_cloud_checkout.py:407` test_when_the_look_is_used_up_the_later_dirs_are_not_asked: AttributeError: None has no attribute 'GIT_WAIT_S'
- `tests/test_cloud_checkout.py:455` test_one_listing_for_two_sessions_and_two_runs_in_a_day_another_after_it: assert 0 == 1
- `tests/test_cloud_checkout.py:484` test_a_new_session_of_a_placed_repository_gets_its_dir_without_a_listing: KeyError: 'folder'
- `tests/test_cloud_checkout.py:508` test_every_stored_line_has_the_dir_after_a_pull_an_append_and_a_merge: AssertionError: assert {None} == {'<test folder>/api'}
- `tests/test_cloud_checkout.py:519` test_neither_key_decides_which_version_of_a_line_is_kept: AssertionError: assert {None} == {'<test folder>/api'}
- `tests/test_cloud_checkout.py:556` test_a_copy_from_before_is_written_again_once: KeyError: 'folder'
- `tests/test_cloud_checkout.py:576` test_a_dir_found_late_rewrites_a_settled_copy_and_starts_no_claude: AssertionError: assert ('settled' == 'settled'
- `tests/test_cloud_checkout.py:597` test_a_gone_dir_stays_until_another_checkout_is_found: AttributeError: module 'moxi_sessions.cloudpull' has no attribute 'pla
- `tests/test_cloud_checkout.py:613` test_a_kept_dir_git_gives_no_answer_for_stays_and_ends_the_look: AttributeError: None has no attribute 'GIT_WAIT_S'
- `tests/test_cloud_checkout.py:630` test_a_session_removed_during_the_look_is_not_written_again: AttributeError: 'NoneType' object has no attribute 'Finder'
- `tests/test_cloud_checkout.py:666` test_a_copy_that_cant_be_written_keeps_its_entry_and_the_next_run_does_it: assert ([])
- `tests/test_cloud_checkout.py:676` test_a_look_that_fails_never_fails_the_pull: AttributeError: 'NoneType' object has no attribute 'Finder'
- `tests/test_cloud_checkout.py:699` test_a_placed_copy_lists_as_a_recent_session_of_its_project: StopIteration
- `tests/test_cloud_memory.py:297` test_a_placed_copy_has_its_projects_label_search_start_list_and_export: AssertionError: assert (True and None == 'alpha')
- `tests/test_cloud_memory.py:327` test_a_copy_stored_without_a_label_gets_one_once_it_is_placed: AssertionError: assert {None} == {'alpha'}
- `tests/test_cloud_memory.py:360` test_a_copys_label_follows_its_dir_and_nothing_else_moves: AssertionError: assert {None} == {'alpha'}
- `tests/test_cloud_merge.py:84` test_a_kept_line_gets_the_store_id_and_loses_its_cwd_and_entrypoint_and_nothing_else: AssertionError: assert ('cca2a89d-24a...-a442f6cb5a32' == 'cca2a89d-24
- `tests/test_cloud_pull.py:70` test_the_store_keeps_the_clouds_lines_with_the_store_id_and_no_pull_cwd_or_entrypoint: AssertionError: assert [{'parentUuid...ummary', ...}] == [{'parentUuid

## Suites run

| Suite | Result | Wall |
|---|---|---|
| sessions, whole (`-n 4`) | 3025 passed, 13 skipped, 0 failed | 65 s |
| memory, whole (`-n 4`) | 1299 passed, 4 skipped (no bwrap), 0 failed | ~60 s |
| `test_cloud_checkout.py` + `test_cloud_took.py`, `-n 2`, five times | 73 passed, 1 skipped each time | 13, 20, 17, 13, 13 s |

The browser tests started with `PLAYWRIGHT_BROWSERS_PATH` pointed at symlinks named for
the pinned build; none failed or errored. Skips are Windows-only tests and memory's
bubblewrap sandbox tests (no `bwrap` here).

Static: `moxi-dev check --static` exit 0 (names, ruff, refs, pronouns, machine, times,
reads, starts all pass; it first refused `folder` bindings under MX3, renamed to
`work_dir`). `moxi-dev check --only lint` exit 1 on deptry's known `_wmi` finding in
`packages/moxi-dev/tests/test_kit.py` alone; contracts kept.

## Failures and causes

None of mine remain. Along the way: a full-suite run was cut off by a restart of this
session's worker and was run again whole.

## Readings the code made me change

- Step 1 with several entries of one repository holding different folders: every
  distinct kept folder is asked, the newest-stamped first; the first git confirms wins,
  the first git doesn't answer ends the look.
- "The hand pull and `pull_previous` look only for the session they pulled": read as
  only that session's repository; the result is written on every entry of that
  repository with stored lines, as the timer's run would, so entries of one repository
  never disagree for a day. Minor; forecloses nothing.
- An entry with no GitHub repository gets `""` even when no git is found (it needs no
  git); with no git, no repository is looked for or stamped. Minor.
- A full look whose kept folder git confirms asks nothing else, so "after a day there is
  another listing" holds for a repository whose look found nothing; the test pins both.
- `pull_locked` gained a keyword `work_dir` (the copy's folder); `cloudmerge` gained
  `bare`, `placed`, `PULL_KEYS`; `cloudpull` gained `place_copies`, `changed_ids`,
  `LOOK_EVERY_S`. None is in sessions' API; no interface number changed.
- The look's time runs on `time.monotonic`; `Finder` reads `LOOK_WAIT_S`/`GIT_WAIT_S` at
  construction so a test can make them small.

## The unreleased core

`moxi.github` and `moxi.git` are both in the core's Unreleased section. `cloudpull`
already imported `cloudrepo`, which imports `moxi.git`, so with a released core (0.1.15)
every importer of `cloudpull` (`cloudcli`, hence `moxi sessions` through `cli.py`,
`cloudtook`, the doctor's cloud row) already failed at import at the start commit. The
new `from moxi import github` in `cloudpull` and `cloudcheckout` sits on that same chain:
the error names `github` instead of `git`, and nothing that imported before now fails.
No guard added; no `version` or `>=` floor touched.

## Decisions left open

- (minor) The scope of a hand pull's write, above.
- (minor) The look's one warning names the exception's type, not its words, so no folder
  can reach the log.
- (minor) A copy from before with `lines_stored` 0 is not rewritten (only entries with
  stored lines are covered, as asked).

## Deploy steps

None: no config, setting, timer or store migration. The first timer run after the
upgrade rewrites each stored copy once (its `entrypoint` comes off; a placed one gains
`cwd`) and tells memory once, which rereads those copies from their start.

## Before the local checks

- Run the four test files above on Windows and macOS; the Windows spelling test runs only
  there.
- A real cloud copy through the recent list, `--project`, the start list and the export
  is not done here.

## The scan

`moxi publishing scan --ci --rev HEAD --from d9d50992150a050e78ae90937f3db92fa0d005f1 .` on
both commits: exit 0, no findings.
