effort: high

# Report: memory export reads a relative remote from the folder git reads it from

## Note on reading, first

Point 7 ("nothing refused or held today goes through afterwards") and the "two relative
addresses with the same text in two folders lead to two different repositories: not refused"
test from DONE WHEN do not fit together if point 7 is read literally. At the start commit
that case is refused, because both texts were resolved against the process's folder. I read
point 7 as covering real refusals, not this false match, which the rule itself removes. So
that case now goes through. Nothing else refused or held at the start commit goes through.
(One more narrow case: a `.`-relative address with a folder git can't give was compared
against the process's folder before. Point 6 now handles it: with a push, the push is held;
with no push, a line says so.)

## Start commit

`1afbf46ad78a2779ab75ac8dcc86e404dcb077c9` (merge "Merge branch 'memory-list'"), taken as
given, on branch `claude/cloud-lf-memory-export`. Nothing of this work was in it already.

## What was built, file by file

- `packages/memory/src/moxi_memory/export.py`
  - `_rooted(text)`: whether a local path is read as it stands: absolute, `~`, or a Windows
    drive path (`C:\...`, `C:/...`). Same set as before.
  - `_relative(url)`: whether git reads an address as a relative local path. That is one
    with a leading dot, or one with no `scheme://` and no colon before its first slash
    (`proj-remote.git`, `remotes/proj.git`). `host:path`, `https://`, `ssh://` and
    `git://` are not relative.
  - `_local_key(url, base=None)`: file:// addresses, `~` paths and absolute paths resolve
    as before. A relative path resolves from `base`, or gives None when `base` is None.
    Paths are still compared resolved (`realpath`), links included.
  - `_remote_base(start)`: asks git once,
    `git -C start rev-parse --is-bare-repository --show-cdup`. In a work tree the answer is
    the top of the work tree `start` is in. In a bare repo it is `start` itself, the folder
    git runs in (see "What git does" below). When git can't say, it gives None with git's
    words.
  - `_with_base(start, urls)`: pairs each address with its base. It asks git for the base
    only when at least one address is relative, so with only absolute paths and remote
    hosts nothing new is asked and nothing new can hold.
  - `_origin_push_urls` and `_project_urls` now return `(address, base)` pairs. Their
    second value also carries git's words when the base of a relative address can't be
    read. `_push_place` then holds the push, or writes a line when nothing is pushed,
    exactly as it does for today's two "git couldn't say ..." cases.
  - `_same_address(left, right)` takes two pairs and compares relative paths, each from its
    own base. Remote-host comparison is unchanged.
  - `_push_place` unpacks the pairs. The refusal text, the hold text and the
    reads-with-no-credentials ask are unchanged.
  - The module text got its half sentence in "The commit and push".
- `packages/memory/src/moxi_memory/doctor.py`: not foreseen by the task. `_export` used to
  pass the config root resolved but not mapped to `_own_checkout` and `_push_place`. It now
  passes `export.project_root(root)`, which also maps a linked worktree to its main work
  tree, as the export does. Without this, the doctor would read a relative project remote
  of a linked-worktree root from that worktree's top, not the main tree's (point 3). The
  "is not a folder" problem text is the same, because it now comes from `project_root`.
- `packages/memory/tests/test_export.py`: new tests (below). No existing test was changed.
- `packages/memory/CHANGELOG.md`: one bullet at the top of Unreleased.
- README.md: unchanged. It says "A local path is pushed as before", which is still true, and
  nothing it says is untrue now.

## What git does (measured here, git 2.43.0)

- Pushing to a relative remote from a subfolder of a work tree resolves it against the top
  of that work tree.
- A worktree of a bare repo, deeper than the bare repo: `git push` from the worktree (and
  from its subfolder) resolved `../dest.git` against the worktree's top, not the bare repo's
  folder. So for "a bare repository reached through a worktree", the base is that
  worktree's top. `project_root` leaves a bare repo's worktree as it is (it has no main
  tree), so the export's root is that worktree, and its top is the base. The test checks
  this against git itself: it pushes a probe, finds which of the two candidate repos got
  it, and asserts that this one is refused and the other is not.
- Inside a bare repo itself, git does not chdir to the repo's folder. From `proj.git/refs`,
  `../dest.git` was resolved against `proj.git/refs`. Run from the bare repo's top, the
  base is the bare repo's folder, which matches point 1. Following git, `_remote_base` gives
  the folder git runs in (`start`) for a bare repo. Run from a bare repo's top, that is the
  same answer as point 1.
- `rev-parse --show-cdup` prints nothing in a bare repo, and `--show-toplevel` dies there.
  That is why the one question asks for `--is-bare-repository --show-cdup`.

## Tests added (tests/test_export.py); "red" means red at the start commit

1. `test_a_relative_project_remote_is_read_from_the_projects_top` (red). The project's
   `origin` is `../proj-remote.git`, the export's push address is that repo's full path, and
   the process runs in a third folder. Result: refused, and no manifest or sessions are
   written.
2. `test_a_relative_push_address_is_read_from_the_export_clones_top` (red). The export's
   push address is relative (`os.path.join("..", ...)`) and the project's is absolute.
   Result: refused.
3. `test_a_root_below_the_top_or_a_linked_worktree_reads_from_the_main_top` (red). The
   roots tried are `--root` below the top, a linked worktree at a different depth, a
   subfolder of that worktree, and `cwd` started in both. Every one is refused.
4. `test_a_bare_projects_relative_remote_is_read_as_git_reads_it` (red). A bare repo with
   `origin = ../proj-remote.git`, reached through a worktree two levels down. The repo
   git's own push reaches is refused. The other candidate is not refused.
5. `test_a_bare_name_with_no_leading_dot_is_a_relative_local_path[proj-remote.git]` and
   `[remotes/proj.git]` (both red). Both are refused.
6. `test_the_same_relative_text_in_two_places_names_two_repos` (red: at the start commit it
   was a false refusal). `../shared.git` in two folders leads to two repos. Not refused: the
   export commits and pushes.
7. `test_a_relative_address_whose_base_git_cant_say_holds_the_push[project]` and
   `[export]` (both red). git fails on the base question. With repo, the push is held with
   today's "git couldn't say which addresses the project's remotes have" or "git couldn't
   say where origin of ... pushes to" and git's words, and nothing is committed or pushed.
   Without repo, it is told in a line and the export goes on.
8. `test_absolute_paths_and_hosts_ask_git_for_no_base` (green at the start commit too). With
   only absolute paths and a remote host, the base is never asked and the export pushes.
9. `test_the_doctor_names_a_relative_address_of_the_projects_own_repo` (red). The doctor
   warns "own repo" for a relative project remote.

No existing test changed its claim. None were removed, loosened or skipped.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12)

- tests/test_export.py at the start commit: 78 passed. With the new tests on the start
  commit's code: 10 failed, 79 passed. After the change: 89 passed (about 4 s).
- tests/test_export.py + tests/test_doctor.py: 118 passed.
- The whole packages/memory suite, 44 files in 8 parts of 6 (`-n 4`): 225 + 291 + 210 + 134
  + 142 + 219 + 150 + 49 = **1420 passed, 4 skipped, 0 failed**, about 75 s of wall time in
  all. The 4 skips are `tests/test_snapshot_sandbox_run.py`, because bubblewrap (bwrap) is
  not on the PATH here. That is the sandbox, not this change.
- Tests that start processes (real git): the 11 new export tests ran five times under
  `-n 2`. All five runs: 11 passed (1.4 to 2.2 s). None waits on time or a socket.
- `moxi-dev check --static`: exit 0, everything passes. An earlier run named four of my test
  names for MX3 ("folder"). I renamed those four tests and the check passed.
- `moxi-dev check --only lint`: exit 1, for one finding only: deptry DEP001 `_wmi` in
  `packages/moxi-dev/tests/test_kit.py:960`. That finding is known from earlier runs and
  is not in this change. Every contract was kept, and memory has no findings.

## Choices

- Bare repo base: I followed git (the folder git runs in) instead of the literal "the
  repository's own folder". The two agree when the root is the bare repo's top. Minor.
  Forecloses nothing.
- The base is asked only when some address is relative. That keeps "nothing new asked"
  for absolute paths and hosts, and it means one git call per side at most. Minor.
- A relative address whose base git can't give is not compared against anything.
  Absolute and host addresses on that side are still compared, so a known refusal still
  goes before the hold (as `test_a_known_refusal_goes_before_a_read_git_gave_no_answer_to`
  asks for today's cases). Minor.
- doctor.py now reads the root through `project_root`, as the export does (see above).
  Minor. It adds no refusal to the export. The doctor may now warn about a config root that
  is a linked worktree the same way the export would treat its main tree.
- `\foo` (a leading backslash) is still read as rooted, as before, not as relative.
- Nothing needed a change outside packages/memory, and no interface number was raised.

## Deploy steps

None: no config, settings or store migration.

## For the lead before the local checks

- Windows and macOS were not run here. The tests build paths with `os.path`/pathlib, use
  no symlinks, and compare folders via `os.path.realpath` (on macOS `/var` is a link to
  `/private/var`).

## Scan

`moxi publishing scan --ci --rev HEAD --from 1afbf46ad78a2779ab75ac8dcc86e404dcb077c9 .`,
run over the build commit with this report in the tree: exit 0, with no findings (its only
output was uv's build lines). It was run again after the report commit, before the push, with
the same result (the final message gives its exit code). My own read of the diff found no
home path, machine name, user name, token or key.
