"""`moxi-dev check`: the checks a change must pass before it merges.

Run from the repository's root as
`uv run --locked moxi-dev check [--full] [--with-dependents] [--base REV]
[--finding L<n>] [--package NAME... | --leave-out NAME...]
[--test-file FILE... | --leave-out-test-file FILE...] [--part K/2 --receipt PATH]`, or as
`uv run --locked moxi-dev check --static` for step 2 alone, as
`uv run --locked moxi-dev check --only STEP [PATH...]` for one step alone, or as
`uv run --locked moxi-dev check --pick [--with-dependents] [--base REV]
[--ignore PATH]` to print what step 3 picks (see the end).
It first reads the worker count and the memory figures, and runs the check under a memory
cap of its own (`moxi_dev.scope`): the `moxi-dev` the caller started stays outside
the scope and watches it, and the steps below run in the scope, as
`python -P -m moxi_dev check` with the same arguments. A bad worker count or figure
stops it there. Where no scope is made (`MOXI_TEST_MEMORY_MAX_MIB=none`, not Linux,
CI, no systemd user manager with the memory controller) the steps run in place, and
the summary's memory field says why. Once the scope's unit is gone, however the check in it ended, the `moxi-dev` the
caller started sweeps what test runs left (`moxi_dev.temp.sweep`): quietly when the
check printed its own summary, else with its line before the outer's summary or its
signal. Which cap the outer starts follows `moxi_dev.scope.choose`: the skip rules hold
unless `memory_cap.required` is true, and where they find a host, `memory_cap.dev_scopes`
true takes the cap from the core, bound to that outer and in `checks` only under an
admitted check, else in `tests`. `--static` and
`--only` run under a bound core run cap at `memory_cap.static_max_mib` outside an
admitted check when the figure is above 0. Inside a run cap they run in place. `--pick`
runs no test and makes no scope.

The check then reads the workspace and the changed paths; a bad workspace, base or
package name stops it there, before any step runs. Then, in order:

1. `uv lock --check`: the committed `uv.lock` matches every package's declarations. A
   stale lock stops the check here.
2. The tag, comment-reference, naming and Ruff checks over the repository's files
   (`moxi_dev.tags`, `moxi_dev.refs`, `moxi_dev.naming`, `ruff`): no short reference ids
   pointing into notes a reader of the repository can't see; every source name, file and
   flag cited by a comment exists or has a live `.refs-allow` entry; public config keys,
   flags, parameters and CLI verbs keep their unit and switch-word rules; code uses the
   house words and naming forms; every exception mark names its rule and reason.
   Then the release step over every workspace member, whatever the change picks
   (`moxi_dev.release`): the core's catalogue lists exactly the module packages, every
   requirement one member places on another admits that member's version, and each
   member has the metadata, the CHANGELOG shape and the README links PyPI needs. A
   package that does not support every CI system may declare an operating-system
   classifier exception with its reason and the work that ends it; each exception is
   printed. Where the check reads changed paths (not under `--full` or `--static`), the
   step also compares each member's `pyproject.toml` at the fork point (step 3) with the
   work tree: a change that alters a member's version or raises its floor on another
   member fails, unless it is that member's release, which dates the version in its
   CHANGELOG; and it merges each member's CHANGELOG into the tip the change lands on
   (`--target`, else the base's) as the landing will, so that a line the change adds
   which would stand under a version the tip has released fails. Each problem's line
   names the member, the field and the fix.
   Then the pronoun step (`moxi_dev.pronouns`): the text each package shows or ships
   (its Python string literals and docstrings, its web sources' strings and comments,
   its README, docs and bundled skills) names the operator neutrally. Each refused word
   is printed as `path:line: word`, with the fix: reword it, or mark a genuine use.
   Then the machine-text step (`moxi_dev.machine_text`): the repository's shipped code,
   docs and tests name no one's machine: no path into one user's home folder in shipped
   text, no name from the running contributor's own private-names list (secrets'), and
   no package-manager command. Each hit is printed as `path:line: machine text: ...`,
   with the fix; the private name itself is never printed.
   Then the shown-time step (`moxi_dev.times`): every shipped Python and TypeScript
   source formats a moment through the core or ui formatter, or carries an `MX7`
   reason or a matching pending row.
   Then the starts step (`moxi_dev.starts`): every shipped Python file starts a helper
   Python with `-P` or `-I`, so it runs the same from every folder, and makes no process
   pool, or carries an `MX8` reason. Each hit is printed as `path:line: starts: ...`, with
   the fix.
   Then the read step (`moxi_dev.reads`): no package names another member it doesn't
   declare. Every member's `.py` files are read for a dynamic import, a module-level
   `pytest_plugins`, a `moxi.modules` load, a child's script, another member's folder
   pulled by a path and a `touches` glob that names a member outside the package's set
   (`moxi_dev.passes.member_sets`, read from the `pyproject.toml` files). Each such read
   is printed as `reads: <package> reaches <member> (<path>:<line>, <mark>)` with the fix,
   the declaration in the package's `[dependency-groups] dev`. A name the step can't read
   is printed `unread`, one line a package, and fails nothing. A plain `import` is the
   lint's (deptry's).
3. Pick the packages. The changed paths are the commits since the branch left `main`
   (`git merge-base main HEAD`, or `--base REV` in place of `main`) plus the working
   tree's staged, unstaged and untracked files. The check runs the packages the change
   touches (`touch`, `pick`): a path under `packages/<p>/` touches `p`, the check's own
   folder `packages/moxi-dev/` included, and one under `packages/` outside every member
   touches nothing. A member's announcement, `src/<name>/module.py`, touches the
   member and the packages whose tests draw every installed module's declarations
   (`DECLARATION_READERS`: services' page lists each module's timers and daemons). A
   root path touches the packages whose tests read it. `README.md`
   touches `memory`, publishing's two workflow files `publishing`, and `ci.yml`,
   `check.yml`, `queue.yml` and `files.yml` `moxi-dev` (`READ_BY`); the other workflows
   (`.github/`), `docs/` and `CONTRIBUTING.md` touch nothing (`PICKS_NOTHING`); the root
   `pyproject.toml` touches `moxi` and `moxi-dev`, the license, the git files and the
   static steps' allow files `moxi-dev`, `tools/web/client.d.ts` `ui` and `moxi-dev`,
   and the lock and `SECURITY.md` nothing (`ROOT_READERS`). A page's generated
   `build-stamp.txt` picks nothing. Any other root path, the web toolchain's other files
   and a root file added later among them, picks every package.

   The default scoped check also picks test files of dependents whose suites are outside
   the pick above. It looks for imports, distribution names and matching `touches`
   marks (`moxi_dev.readers`). From a test helper it follows the imported names
   and the code that runs on import. The finder skips `conftest.py`. It then picks
   other packages' browser test files that draw a member's declared words the change
   changes, whatever the packages depend on (`moxi_dev.page_readers`): a change to a
   member's `module.py`, or to a file it takes a value from, is read against the fork
   commit as the declarations it changes (`DAEMONS` `title`), text with a space in it
   alone counting as words; a package draws one when a shipped source of its reads the
   core's declarations and names the declaration and its key, and there its browser
   test files that hold a text the change took out or put in (or, for words it can't
   read, that name the member) are picked. A changed page, component or form is read
   as the `moxi-<member>-` tags and events a changed page source (`web/src`) defines,
   or, for one that defines none, the page files that import it, and as the routes
   under `/m/<member>` the changed lines of its page server name (its whole route when
   they name none): every other package's browser test file that names one is picked. Such a
   package's files run with their browser tests, as its suite would. Before the first
   suite, and again after the suites for a tip that moved while they ran, a browser
   test file that reads the change and that the tip of the base (`main`, `--base`, or
   `--target`) holds while this tree lacks it, or holds an older form of it, is named,
   `moxi-dev check: main holds <package>/<file>, which reads ...; merge main, then
   check again`, and fails the check (`behind:` on the summary line); one named before
   the first suite ends the check there. A tip that can't be read here is said and
   fails nothing. The merge queue's wider check
   covers the core's
   dependents, the tests of the core and moxi-dev, the rest of other packages' browser
   tests, and reads the source does not show.

   With `--with-dependents` the pick is wider, as CI runs it. A path under
   `packages/moxi-dev/` picks every package. A path under `packages/` outside every
   member, and every root path but those `READ_BY` and `PICKS_NOTHING` name, the lock,
   root `pyproject.toml` and `tools/web/client.d.ts` among them, picks every package.
   A page's generated `build-stamp.txt` picks its package, and a member's `module.py`
   the member and `DECLARATION_READERS`. Then every
   package that depends on a picked one, by its declared dependencies or optional
   dependencies, is picked too, and so on until nothing is added: a plain path filter
   would skip a dependent's tests and its contract check. Last, each package whose
   dependency groups name a package picked so far is picked, once: the change reaches
   its tests but not what it ships, so nothing that depends on it is picked for it. A
   break that only such a package's dependents would show is left to a run of every
   package. An edge to `moxi-dev` is left out of both, since every package lists it in
   its dev group.
   `--with-dependents` goes with `--base`, `--finding`, `--pick`, `--leave-out` and the
   merge queue's package jobs; with `--full`, `--static` or `--only` it is a usage
   error. `--full` picks every package.

   `--package NAME` and `--leave-out NAME` select packages by hand, each given once for
   each package it names; a NAME is a package's folder under `packages/` or its
   distribution name (`chosen_packages`, which `moxi-dev timed --package` reads too).
   `--package` checks exactly the named packages, in the workspace's order, and adds no
   dependent; it replaces the pick, or `--full`'s every package. `--leave-out` checks
   every package the check would otherwise take but the named ones: every package but
   them under `--full`, the pick less them without it. Either way the changed paths
   still choose the `touches` tests below, and `--full` still runs every tier but
   `live`. A name that names no workspace package stops the check with exit 2, the
   names on stderr (`--package names no workspace package: <names>`, or
   `--leave-out`). A selection that leaves nothing checks as an empty pick does. The
   lock and the whole-tree static steps run whatever the selection; the steps below
   run for the selected packages only, and the summary's `packages:` names them. A
   Windows and macOS CI group jobs run parts of the workspace this way, each inside its
   own time limit.

   `--test-file FILE` and `--leave-out-test-file FILE` split one package's suite by
   file, with exactly one `--package`: each FILE is a test file's name in the package's
   `tests` folder (`test_finish.py`), given once for each file. `--test-file` runs those
   files alone; `--leave-out-test-file` runs every file of the suite but those, so a
   test file added later runs there. A FILE that names no test file there stops the
   check with exit 2 (`--test-file names no test file of <package>: <names>`). Two CI
   jobs that give one list to each run the whole suite between them, side by side. A
   run of part of a suite keeps no durations record and reads no delta: its times are
   not the commit's.

   With rounds' list of line passes in `MOXI_ROUNDS_PASSED` (`PASSED_ENV`; it has no
   flag), and outside `--full`, `--finding`, `--package`, `--static`, `--only` and
   `--pick`, which run what they name, the check then runs the listing finder
   (`moxi_dev.listing`) over the pick and asks `moxi_dev.passes.standings` which picked
   packages stand on a pass, printing one line for each with the commit and how it
   stands. A package standing on a pass at the tip itself is skipped whole; one standing
   on a pass at an earlier commit gets no lint and runs only its test files that list
   installed modules, as its suite would run them (named on pytest's command line), or
   nothing when it has none. On a worktree with changes nothing is skipped, and the
   check says so. Nothing stands on a pass git gave no answer about, and a line says so
   with git's words. The lock, the static steps, the stamps, the sync and the finder run
   whatever stands. A list that can't be read stops the check (exit 2).
4. Check the build stamps of every package that has a web page (`moxi-dev stamp`, on the
   working tree), whatever the pick: built files that lag their sources fail here, with
   no Node. Thus a hand-edited stamp still fails when the touched pick picks no package.
   Then, when `node` and `npm` are on PATH and the root's `node_modules` exists,
   `npm run check` compares the built files byte for byte with what the pinned
   toolchain makes from their sources, so a built file edited by hand fails too. Without
   them a printed line says the compare was left out and why. Where the check picks by
   the changed paths and one of them is a web input (`stamp.is_input`: a package's `web/`
   files, `tools/web/`, the root's npm lock) or a built file (`stamp.is_output`: a file
   under a package's `src/moxi_<name>/web/`), the line also says the change touched web
   inputs or built files and the step fails (`web fail`), since the check could not
   check that change; otherwise, under `--full` and under `--package`, it reads
   `web skipped` and passes. Once the compare passes, a check whose changed paths hold a
   web input, and a `--full` check, run every web workspace's Node tests with
   `npm test --workspaces --if-present` (`NODE_TESTS`), the merge queue's web job's line,
   so a change to one page runs the tests of every page that reads it; a failure reads
   `web fail`. A check whose changes hold no web input, and a `--package` check without
   `--full`, run no Node tests. A failure here stops the check.
5. Sync the check's own environment, `.moxi-dev/env-3.12` under the root, with every
   package, extra and group at the lowest Python the packages support. The root's own
   `.venv` is never touched. A failed sync stops the check here.
6. For each picked package, the contract's import rules: import-linter and deptry, run
   in that environment with a configuration written from the package's declarations
   (`moxi_dev.lint`, which writes it under `.moxi-dev/lint/`).
7. The parallel pass: run each picked package's tests in a pytest session of its own,
   from the package's directory (each has its own conftest, and test names repeat across
   packages), always spread over workers: `-n N`, where N is the CPUs this process may
   run on, at most `MOXI_TEST_WORKERS` when that is set, and never less than one. This
   pass is never serial, so N is passed explicitly: pytest-xdist's
   `PYTEST_XDIST_AUTO_NUM_WORKERS` (which can turn `-n auto` into a serial run) and the
   caller's `PYTEST_ADDOPTS` are dropped from the suites' environment, and an option that
   would undo the workers (`--pdb`) makes pytest refuse the run. Each session hands its
   tests to its workers by pytest-xdist's work stealing (`--dist worksteal`): a worker
   starts with an even, contiguous share of the collection and, once it runs out, takes
   half of what the busiest worker has left, so a run of slow tests in neighbouring files
   is spread over the workers instead of waiting on one. A session that runs browser tests
   with declared browser tooling takes at most `BROWSER_WORKERS` of them, since each of
   its workers drives its own Chromium; a package found only by its `browser` marker
   keeps all N.

   Each package's run has a wall-clock bound, `SUITE_BOUND_S` (900 s) unless
   `MOXI_TEST_SUITE_BOUND_S` sets another number of seconds. At the bound the check ends
   the run and every process under it (`moxi.proc.run`: its process group on Linux and
   macOS, its job on Windows), prints a line naming the package and the bound, and fails
   that package; the other packages still run. A check whose only failures are such
   packages exits 75 (`moxi.exit.TEMPFAIL`), not 1. `STACKS_LEAD_S` (10 s) before the
   bound, each process of the run still going writes every thread's stack to a file of
   its own in `.moxi-dev/run/<package>.stacks/` (the test kit's `MOXI_TEST_STACKS`), and
   the line names that folder. A run that ends in time leaves no such folder.

   A check ended by SIGINT, SIGTERM or SIGHUP (Ctrl-Break on Windows) ends the run under
   way with its tree before it exits, with 128 plus the signal's number for the others
   than SIGINT; a signal the check was started ignoring (as nohup leaves SIGHUP) stays
   ignored. One killed outright (SIGKILL, or TerminateProcess on Windows) can do
   nothing, so the run watches it (the kit's `MOXI_TEST_PARENT_PID`) and ends itself and
   every process under it within a few seconds.

   What runs is the package's plain `pytest` (its `-m` deselects the `browser`, `slow`,
   `build` and `live` tiers), and besides it, through the test kit's variables
   (`moxi_dev.testing`): a tier test marked `touches` whose glob matches a changed path;
   with `--full`, every tier but `live`; with `--finding L<n>`, only the tests marked
   with that finding (one reported issue, named by an L and a number, which
   `@pytest.mark.finding` gives the tests that cover it), whatever their tier but `live`.
   `--finding` picks as the check it goes with: the touched packages, or with
   `--with-dependents` the wider pick. Under `--finding` a package where no test carries
   it counts as `none`, not as a failure, but a check where no package has one fails,
   and without `--with-dependents` its line says a test in a package that depends on
   them needs that flag. A finding whose tests are all timed counts as found: the check prints
   `L<n>: its tests are timed; moxi-dev timed --finding L<n> runs them` and passes
   having run none of them. A `live` test never runs here.

   A package with a `browser` marker in its tests, or whose declarations name Playwright
   or moxi-ui with its `testing` extra, runs its browser tests as well, beside the rest,
   when Playwright's Chromium starts in the check's environment. When it can't, a
   printed line says why and the package's browser tests are left out, even those
   `--full` or a changed path would put back (`MOXI_TEST_LEAVE_OUT=browser`).

   A test marked `timed` asserts a wall-clock budget, which a busy machine breaks
   whatever the check does (`moxi_dev.testing`, Timed tests). The check runs no timed
   test, in any form: the pass holds back every timed test it would have run
   (`MOXI_TEST_TIMED=hold`), the kit names them in the suite's durations, and
   `moxi-dev timed` runs them on their own. A package whose pass ran nothing because
   every test it chose was timed counts as `none`.

   A check keeps its tests' temp on disk, whatever `MOXI_TEST_TEMP` says
   (`moxi_dev.temp.for_check`): with `ram` on Linux, or with the setting unset and a
   `PYTEST_DEBUG_TEMPROOT` in memory, the suites get `MOXI_TEST_TEMP=disk`; off Linux
   `ram` reaches them as it is and each suite runs it as `disk`. Otherwise both reach
   the suites as the caller set them. No step passes `--basetemp`. Outside a test the
   check sweeps what earlier runs left in memory or in the short roots
   (`moxi_dev.temp.sweep`) at its start, after each suite's pytest returns and at its
   end, and prints a line for each sweep that removed something.

   After the touched suites, each dependent package's added files run in one session
   with the same workers and bound. The check prints each file and why it ran. The
   sessions run even when the touched suites stand on earlier passes.
8. Read each suite's durations (the kit writes them), keep the commit's record and find
   the newest record on `main` to compare with (`moxi_dev.durations`). Sessions of added
   files earn no package pass and contribute no commit durations.
9. Print one summary line, the last line of the output: the commit, the packages (with a
   list, then `skipped <package>@<commit>` for each package that stood, or `skipped
   none`), the lock, tag, reference, name, Ruff, release, pronoun, machine-text,
   shown-time, read, stamp, web, sync, starts and lint results, each package's tests and
   seconds (and `without its browser tests` where
   Chromium couldn't start), the added sessions' results and seconds under `readers:`
   when any ran, `timed held <n>` with the number of timed tests the suites
   held back (`timed none` when they held none, `timed not run` when the suites never
   ran), the tests' own seconds with the slowest 5 %'s share of them and the delta
   against main, where the tests kept their temp (`temp disk`, with the reason when the
   check moved a memory choice to disk; `temp PYTEST_DEBUG_TEMPROOT` when the caller's
   root on disk was kept; and how many suites kept it in memory after all, read from
   their durations, with why), the memory field, the total and the exit code. Before it,
   the check ends any process it left running in its scope and says how many, and it
   warns when it held 90 % of its line or more, or waited on memory for 10 s or more.

   The memory field names the scope's peak, the most memory it held that it couldn't
   give back (`held`), its line (95 % of MemoryHigh), MemoryHigh, MemoryMax and the
   seconds it stalled on memory; or `not capped (<why>)`; or how a memory end ended it:
   `ended past its line (...)`, `killed at its cap (...)`, `killed while the machine ran
   short (...)`; or `not run` under `--static`. A caller's SIGINT, SIGTERM or SIGHUP
   prints the scope's memory state at once and ends the check by that signal, with no
   summary.

The tags, references, names, Ruff, release, pronoun, machine-text, shown-time, starts and
read steps all run even when one before them failed, as do each package's lint and each package's
tests, so one run shows every failure of its kind. Outside `--full`, when a static step
failed the check stops there, printing `moxi-dev check: a static step failed, so the
check stops before the packages' steps`, and when a package's lint failed it stops before
the suites, printing `moxi-dev check: a package's import rules failed, so the check runs
no tests`; the steps it skipped read `not run` in the summary, `timed not run` and `no
suites run` among them. `--full` stops at neither: a failed static step or lint still
lets every suite run.

The exit code is 0 only when every step passed; 75 (`moxi.exit.TEMPFAIL`) when the
only failures are packages whose test run the check ended at their bound, those the
summary line gives as `ended at its bound`, which says the machine, not the tree, failed
the check; 1 when anything else failed, with or without such a package, or the check was
ended for memory; and 2 when the check could not start or a step could not be run (not in a
workspace, a member with no readable `pyproject.toml` or no project name, no merge base, a
bad `MOXI_TEST_WORKERS`, `MOXI_TEST_MEMORY_HIGH_MIB`, `MOXI_TEST_MEMORY_MAX_MIB`,
`MOXI_TEST_TEMP`, `--finding`, `--package`, `--leave-out`, `--test-file` or
`--leave-out-test-file`, a memory scope that could not be made where one was
expected, `uv` not on PATH, a private-names list secrets can't read). The summary line is
printed in every case but a caller's signal.

`--static` reads the workspace and runs step 2 alone, over the whole repository: the
tag, comment-reference, naming, Ruff, release, pronoun, machine-text, shown-time and read
steps, with the same printed lines, the same summary line (every other step `not run`,
`packages: none`, `temp not run`, `memory not run`) and the same exit codes. It reads no
changed paths and no worker count, makes no memory scope and runs no lock check, so no
step needs the network. It starts no test, so it reads no `MOXI_TEST_TEMP`, chooses no
temp root and sweeps nothing.

`--only STEP [PATH...]` runs one step alone. The whole-tree steps (`refs`, `names`,
`ruff`, `pronouns`, `machine`) each read the whole tree and print their
findings, those under the PATHs when any are given, and exit 1 on a printed finding.
`--only lint` runs step 6 alone: it syncs the check's environment as step 5 does, then runs the import
rules of the packages the PATHs are in (read from the root, as the other steps read
them), or of every package when none is given, printing each tool's findings, and ends
with one line naming the packages, the sync, the lint and the exit code: 1 when the sync
or a package's lint failed, 2 when the workspace can't be read or a PATH is in no
package. It runs no lock check, static step, stamp or test.

`--pick` reads the workspace and the changed paths as step 3 does. It prints one JSON
line and runs no check steps. `packages` gives the picked packages' folders under
`packages/` in workspace order, the list the workflows use for their jobs.
`readers` gives the added files, each with its `package`, package-relative `file`, and
`reads` listing the touched `package` and the kind of read (`via`): `import`,
`distribution`, `touches`, or `words <NAME> <key>` for a declaration it draws. Each added
file is also said on stderr, on a line of its own:
`moxi-dev check: pick: <package>/<file> reads <package> via <via>, ...`; `page <name>`
is a changed page's name it names. A reader test the tip of the base holds and this
tree lacks is said on stderr as the check says it, and changes no exit code. With
`--with-dependents`, `readers` is empty and `packages` holds the wider pick. It exits 0,
or 2 with the reason on stderr and nothing on stdout when the workspace or the base
can't be read.

`--ignore PATH`, which may be given more than once, goes with `--pick` alone (with any
other mode it is a usage error). Each changed path equal to a PATH, as git names it from
the root, is dropped before the touch and dependents rules run, so it picks nothing,
and the JSON gains `"ignored"`: the changed paths dropped, sorted (`[]` when no PATH was
among them). Without `--ignore` the pick and its line are as above.

`--package` and `--leave-out` refuse each other, `--static`, `--only` and `--pick` (a
usage error, exit 2); they combine with `--full`, `--base` and `--finding`. `--package`
normally adds no dependent. With `--with-dependents`, a merge-queue package job instead
keeps the named package from the wider pick and runs only its package steps; a name the
pick does not hold stops the check with exit 2. `--leave-out` takes the wider pick.
`--test-file` and `--leave-out-test-file` refuse each other, and each refuses a check
without exactly one `--package` (a usage error, exit 2).

The receipt. `--part K/2 --receipt PATH` runs one of the two parts of a check: the same
plan as the check without it (the pick, the dependent files, the whole-tree steps, the
stamps and the lint), with every suite and every session of dependent files given the
kit's `MOXI_TEST_PART=K/2` (`moxi_dev.testing`, Selection), so each keeps every second
test of what the rest of its selection leaves, the timed hold the last of it, in pytest's
own collected order, from the Kth on: a held timed test is in neither part, and each part
holds back the same ones. The two parts of one tree, base and selection hold each test of the check once.
Nothing stands on a line pass (`MOXI_ROUNDS_PASSED` is not read), and the check keeps no
durations record and reads no delta: a part's times are not the commit's. `--part`
takes `1/2` or `2/2` and needs `--receipt`, `--receipt` needs `--part`, and neither goes
with `--static`, `--only` or `--pick`; every other form is a usage error (exit 2)
before anything runs. The summary line names the part after the packages.

The receipt at PATH is JSON (`Receipt`), replaced whole at each write (a part file
beside it, then a rename), so a kill in the middle of a write leaves the last one: it
has `format` 1, `tip` (HEAD's commit), `base` (the commit `--base`, else `main`,
names), `part`, `packages` (the pick's folders), `steps` (the lock's, each whole-tree
step's, the stamps', the web's, the sync's and the lint's results, by the summary's
words), `complete` and `sessions`. The first thing a part does, before it reads the
base, the workspace or git, is remove what an earlier run left at PATH, so a check that
stops before its first write leaves no receipt; one that can't be removed stops the
check with exit 2 before anything runs. It is first written once the packages are picked,
with `sessions` null; then, before the first session runs, with every session of the
plan, the touched suites and then the dependent files' sessions; then again as each
session ends, and once more as the check ends, however it ends. Each session has its
`package`, its `role` (`suite`, or `readers` for dependent files), its `files` (the
sorted file arguments, as paths with `/`), its `selector` (whether changed paths lift
tiers, the findings, the tiers left out, the marker expression, null for the package's
own `-m`, the part, the tiers and the timed hold) and `browser` (`run`, `left out` when
Chromium can't start, or null when the session runs no browser tests); and, once it
ends, from what the kit says in its durations file (`durations.load_part`): `collected`
(the tests before the cut, the held ones not among them), `digest` (the SHA-256 of the UTF-8 JSON array of their ids
in order), `selected`, `ran`, `omitted` (the tests of a tier left out), `agree` (every
xdist worker collected the same), `empty` (the half proves empty, below), `exit` and
`cut` (ended at its bound, `exit` null). `complete` is true only when every session of
the plan ran to its end (pytest's exit 0, 1 or 5) with its collection, every worker
agreeing, and ran every test it selected; a run cut or interrupted in the middle, a
check that stopped before its sessions, or a session whose run said nothing of its
collection reads false. `complete` says the coverage, not the result: a failed test
reads in `exit`.

A session whose pytest ends with exit 5 (no test) passes as `none` under `--part` when
its collection proves an empty half: one test or more collected before the cut, none
selected, and the stride of K/2 giving this part none; or none collected before the cut
and none selected in a run that held one timed test or more (`durations.load_held`), so
the hold left the session no test in either part, as it leaves the whole check none.
Without that proof exit 5 is what it is in every other check.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePath
from typing import Callable, Iterator, Mapping, Protocol, Sequence

from moxi import config, git, proc
from moxi import exit as codes
from moxi.paths import REAL_PLACES_ENV, publish_real_places

from . import (durations, gitcalls, lint, machine_text, naming, page_readers, passes, pronouns,
               readers, reads, refs, ruff_check, scope, stamp, starts, temp, times)
from .kit_names import (CHANGED_ENV, DURATIONS_ENV, FINDING_ENV, FINDING_NAME,
                        LEAVE_OUT_ENV, PARENT_PID_ENV, PART_ENV, SELECTION_ENV,
                        STACKS_AT_ENV,
                        STACKS_ENV, TIERS_ENV, TIMED_ENV, durations_journal,
                        durations_journals)
from .scope import CORE_SCOPE_ENV, SCOPE_ENV, WORKERS_ENV

PYTHON = "3.12"
ENV_DIR = Path(".moxi-dev") / f"env-{PYTHON}"
LINT_DIR = Path(".moxi-dev") / "lint"
RUN_DIR = Path(".moxi-dev") / "run"       # this run's changed paths and suites' durations
SYNC_ARGS = (
    "uv",
    "sync",
    "--locked",
    "--all-packages",
    "--all-extras",
    "--all-groups",
    "--python",
    PYTHON,
)
#: Seconds one package's test run may take before the check ends it, in place of
#: `SUITE_BOUND_S`.
SUITE_BOUND_ENV = "MOXI_TEST_SUITE_BOUND_S"
#: The list of line passes rounds hands a check it runs (`moxi_dev.passes.parse_list`);
#: the check reads it and never sets it, and no suite inherits it.
PASSED_ENV = "MOXI_ROUNDS_PASSED"  # noqa: MX2 -- command contract owned by rounds
#: How long one package's test run may take, wall clock, before the check ends it: well
#: under an hour, and a few times the slowest package's run on a 16-CPU machine.
SUITE_BOUND_S = 900.0
#: How the check's suites hand tests to their workers: pytest-xdist's work stealing. Each
#: worker starts with an even, contiguous share of the collection, and one that runs out
#: takes half of what the busiest has left, so slow tests in neighbouring files are spread
#: over the workers instead of queued on one. The check, the pre-check's parts and its
#: settings all read them here, so the three agree.
DIST_ARGS: tuple[str, ...] = ("--dist", "worksteal")
#: npm's arguments for every web workspace's Node tests, the merge queue's web job's test
#: line: after a passing compare, a check over a web input and a `--full` check run them.
NODE_TESTS: tuple[str, ...] = ("test", "--workspaces", "--if-present")
#: The most workers a suite takes that runs browser tests with declared browser tooling
#: (`declares_browser`). Under work stealing every worker of such a suite drives its own
#: Chromium until it exits, so its memory grows
#: with its workers; this many keeps a check's held memory where it was before the
#: workers stole work.
BROWSER_WORKERS = 6
#: How long before a run's bound its processes write their stacks (the kit's
#: `MOXI_TEST_STACKS_AT`); at most half the bound.
STACKS_LEAD_S = 10.0

class Run(Protocol):
    """A step's command, run from `cwd` with `env`; returns the exit code. With
    `timeout_s`, past that many seconds it ends the command and everything it started and
    raises `subprocess.TimeoutExpired`. Tests replace it."""

    def __call__(self, cmd: Sequence[str], cwd: Path, env: Mapping[str, str], /, *,
                 timeout_s: float | None = None) -> int: ...


# The lint's commands for a package: (package dir, work dir, every member's dir).
Plan = Callable[[Path, Path, Sequence[Path]], list[lint.Command]]


#: Whether this is Windows, where a virtual environment keeps its programs in `Scripts`
#: and names them `<name>.exe`; tests replace it.
WINDOWS = os.name == "nt"


def venv_bin(venv: Path) -> Path:
    """The directory of a virtual environment's programs: `Scripts` on Windows, else
    `bin`."""
    return venv / ("Scripts" if WINDOWS else "bin")


def venv_program(venv: Path, name: str) -> Path:
    """A program a virtual environment installs (`python`, a console script), by its
    name: `Scripts\\<name>.exe` on Windows, else `bin/<name>`."""
    return venv_bin(venv) / (f"{name}.exe" if WINDOWS else name)


class CheckError(Exception):
    """The check can't start; the message says why."""


@dataclass(frozen=True)
class Package:
    dir: str                 # its directory under packages/
    dist: str                # its distribution name, normalized
    path: Path
    # the workspace packages its dependencies and optional dependencies name
    requires: frozenset[str] = frozenset()
    # those only its dependency groups name: what its own tests and tools use
    dev_requires: frozenset[str] = frozenset()
    browser: bool = False    # it has browser tests or declares browser test tooling
    # its declarations name browser test tooling, whose fixtures start a Chromium in
    # every worker of its session
    declares_browser: bool = False


def normalize(name: str) -> str:
    """A distribution name in its normal form (`Moxi_Sessions` reads `moxi-sessions`)."""
    return re.sub(r"[-_.]+", "-", name).lower()


_NAME = re.compile(r"\s*([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)")
_EXTRAS = re.compile(r"\s*\[([^\]]*)\]")
_BROWSER_MARK = re.compile(rb"\bpytest\s*\.\s*mark\s*\.\s*browser\b")


def requirement_name(requirement: str) -> str | None:
    """The distribution a requirement string names, normalized; None if it names none."""
    match = _NAME.match(requirement)
    return normalize(match.group(1)) if match else None


def requirement_extras(requirement: str) -> frozenset[str]:
    """The extras a requirement string asks for, normalized."""
    match = _NAME.match(requirement)
    extras = _EXTRAS.match(requirement, match.end()) if match else None
    if not extras:
        return frozenset()
    return frozenset(normalize(name.strip()) for name in extras.group(1).split(",")
                     if name.strip())


def _run_strings(data: dict) -> list[str]:
    """The requirement strings of a package's dependencies and optional dependencies."""
    project = data.get("project", {})
    strings = list(project.get("dependencies", []))
    for extra in project.get("optional-dependencies", {}).values():
        strings += extra
    return strings


def _group_strings(data: dict) -> list[str]:
    """The requirement strings of a package's dependency groups."""
    # An {include-group = ...} entry names a group of the same file, read here anyway.
    return [entry for group in data.get("dependency-groups", {}).values()
            for entry in group if isinstance(entry, str)]


def _requirement_strings(data: dict) -> list[str]:
    return _run_strings(data) + _group_strings(data)


def _required(strings: Sequence[str]) -> set[str]:
    return {name for name in map(requirement_name, strings) if name}


def declares_browser(data: dict) -> bool:
    """Whether a package's declarations name Playwright, or moxi-ui with its `testing`
    extra, whose fixtures start a Chromium in every worker that runs a browser test."""
    for requirement in _requirement_strings(data):
        name = requirement_name(requirement)
        if name in ("playwright", "pytest-playwright"):
            return True
        if name == "moxi-ui" and "testing" in requirement_extras(requirement):
            return True
    return False


def has_browser_marker(path: Path) -> bool:
    """Whether a Python file under a package's `tests/` names the `browser` marker."""
    for test_path in (path / "tests").rglob("*.py"):
        try:
            if _BROWSER_MARK.search(test_path.read_bytes()):
                return True
        except OSError:
            continue
    return False


def load_workspace(root: Path) -> list[Package]:
    """The workspace's packages, in the order the root's `members` names them."""
    try:
        data = tomllib.loads((root / "pyproject.toml").read_text())
        members = data["tool"]["uv"]["workspace"]["members"]
    except (OSError, KeyError, tomllib.TOMLDecodeError) as exc:
        raise CheckError(f"{root} is not a uv workspace root ({exc})") from exc
    loaded = []
    for member in members:
        path = root / member
        try:
            package_data = tomllib.loads((path / "pyproject.toml").read_text())
            name = package_data["project"]["name"]
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise CheckError(f"workspace member {member}: no readable pyproject.toml "
                             f"({exc})") from exc
        except (KeyError, TypeError) as exc:
            raise CheckError(f"workspace member {member}: its pyproject.toml names no "
                             f"project") from exc
        declared = declares_browser(package_data)
        loaded.append((path, normalize(name), _required(_run_strings(package_data)),
                       _required(_group_strings(package_data)),
                       declared or has_browser_marker(path), declared))
    dists = {dist for _, dist, _, _, _, _ in loaded}
    return [Package(dir=path.name, dist=dist, path=path,
                    requires=frozenset((run & dists) - {dist}),
                    dev_requires=frozenset((dev & dists) - run - {dist}),
                    browser=browser, declares_browser=declared)
            for path, dist, run, dev, browser, declared in loaded]


# The check's own distribution. Every package lists it in its dev group, so picking
# ignores edges to it. A change to it touches it alone; with the dependents, it picks
# every package.
CHECK_DIST = "moxi-dev"

# The packages whose tests draw what every installed module declares in its `module.py`
# (its `TIMERS`, `DAEMONS` and the like), each a folder in `packages/`: a change to any
# member's `module.py` picks them, under each rule. services' page lists every module's
# timers and daemons, its browser tests included.
DECLARATION_READERS = ("services",)

# Root paths that hold no package's code, tests or declarations: a change to one picks
# no package (the whole-tree steps still read it), unless `READ_BY` names it. Any other
# root path picks every package, unless `ROOT_READERS` names it for the touched pick.
PICKS_NOTHING = frozenset({".github", "docs", "CONTRIBUTING.md", "README.md"})

# Root paths a package's tests read, each with that package's folder in `packages/`: a
# change to one picks the package. memory's contract test reads the package table in the
# root README; publishing's tests hold its workflow files equal to its templates; the
# check's own tests hold the full check's workflow, a branch tip's, the merge queue's and
# the one that runs named test files.
READ_BY = {"README.md": "memory",
           ".github/workflows/publishing.yml": "publishing",
           ".github/workflows/release.yml": "publishing",
           ".github/workflows/check.yml": "moxi-dev",
           ".github/workflows/ci.yml": "moxi-dev",
           ".github/workflows/files.yml": "moxi-dev",
           ".github/workflows/queue.yml": "moxi-dev"}

# Root files the touched pick reads more narrowly than every package, each with the
# folders in `packages/` whose tests read it, or pin the rules of the step that reads it.
# The core's catalogue test reads the root pyproject.toml, as the check's release,
# workflow and check tests read the workspace; the check's `new`, tick and stamp tests
# copy the license and the git files; the allow files configure the static steps whose
# rules the check's tests pin. The lock and SECURITY.md touch no package: no test reads
# them, and the lock's reach is the dependents' pick's. Under `--with-dependents` each of
# these picks every package, as any root path outside `READ_BY` and `PICKS_NOTHING` does.
ROOT_READERS = {"pyproject.toml": ("moxi", "moxi-dev"),
                # ui's tests/test_web.py and moxi-dev's tests/test_stamp.py read this.
                "tools/web/client.d.ts": ("ui", "moxi-dev"),
                "LICENSE": ("moxi-dev",),
                ".gitignore": ("moxi-dev",),
                ".gitattributes": ("moxi-dev",),
                ".public-paths": ("moxi-dev",),
                ".refs-allow": ("moxi-dev",),
                ".residue-allow": ("moxi-dev",),
                "uv.lock": (),
                "SECURITY.md": ()}

def chosen_packages(packages: Sequence[Package], names: Sequence[str],
                    option: str = "--package") -> list[Package]:
    """The workspace packages `names` names, each by its directory under `packages/` or
    its distribution name, in workspace order; every package when `names` is empty.
    Raises CheckError naming each name that names none, as `option` was given it."""
    if not names:
        return list(packages)
    known = {name: package for package in packages
             for name in (package.dir, package.dist)}
    unknown = [name for name in names if name not in known]
    if unknown:
        raise CheckError(f"{option} names no workspace package: {', '.join(unknown)}")
    wanted = {known[name].dist for name in names}
    return [package for package in packages if package.dist in wanted]


def test_file_args(package: Package, names: Sequence[str],
                   left_out: Sequence[str] = ()) -> list[str]:
    """The pytest arguments that run only the test files `names` of `package`
    (`--test-file`), or every file of its suite but `left_out` (`--leave-out-test-file`):
    each a file's name in the package's `tests` folder. None of either gives none. Raises
    CheckError naming each name that names no test file there."""
    given = list(dict.fromkeys(names or left_out))
    if not given:
        return []
    option = "--test-file" if names else "--leave-out-test-file"
    tests_dir = package.path / "tests"
    unknown = [name for name in given
               if PurePath(name).name != name or not name.startswith("test_")
               or not name.endswith(".py") or not (tests_dir / name).is_file()]
    if unknown:
        raise CheckError(f"{option} names no test file of {package.dir}: "
                         f"{', '.join(unknown)}")
    paths = _test_paths(given)
    return paths if names else [f"--ignore={path}" for path in paths]


def _test_paths(names: Sequence[str]) -> list[str]:
    return [str(Path("tests", name)) for name in names]



@dataclass(frozen=True)
class Touch:
    """What one changed path touches, as folders under `packages/`, under each rule: the
    touched pick and the dependents' pick. None is every package."""
    touched: frozenset[str] | None
    wide: frozenset[str] | None


def touch(packages: Sequence[Package], path: str) -> Touch:
    """What `path` touches among the workspace's `packages`, under each rule.

    A path under a member's folder touches that member, except a page's generated
    `build-stamp.txt`, which touches nothing in the touched pick and its member with the
    dependents. A member's `module.py` touches the member and `DECLARATION_READERS`, under
    each rule. One in `CHECK_DIST` picks every package. A path under
    `packages/` outside every member touches nothing, and with the dependents picks every
    package. A root path touches the package `READ_BY` names, nothing when its first part
    is in `PICKS_NOTHING`, the readers `ROOT_READERS` names for the touched pick (the
    `tools/web/client.d.ts` readers are `ui` and `moxi-dev`), and every package otherwise;
    with the dependents only `READ_BY` and `PICKS_NOTHING` narrow it."""
    by_dir = {package.dir: package for package in packages}
    parts = path.split("/")
    if parts[0] == "packages" and len(parts) >= 2:
        if len(parts) >= 3 and parts[1] in by_dir:
            member = frozenset({parts[1]})
            if path == stamp.stamp_path(parts[1]):
                return Touch(frozenset(), member)
            if len(parts) == 5 and parts[2] == "src" and parts[4] == "module.py":
                announced = member | frozenset(DECLARATION_READERS).intersection(by_dir)
                return Touch(announced, announced)
            if by_dir[parts[1]].dist == CHECK_DIST:
                return Touch(member, None)
            return Touch(member, member)
        return Touch(frozenset(), None)
    if path in READ_BY:
        reader = frozenset({READ_BY[path]}).intersection(by_dir)
        return Touch(reader, reader)
    if parts[0] in PICKS_NOTHING:
        return Touch(frozenset(), frozenset())
    if path in ROOT_READERS:
        return Touch(frozenset(ROOT_READERS[path]).intersection(by_dir), None)
    return Touch(None, None)


def pick(packages: Sequence[Package], paths: Sequence[str], *,
         with_dependents: bool) -> list[Package]:
    """The packages the changed paths pick: the touched ones (`touch`), or with
    `with_dependents` the wider pick and the packages that depend on one.

    The wider pick follows `Package.requires` from package to package until nothing is
    added, then adds each package whose `Package.dev_requires` names one so reached, and
    follows nothing on from those. An edge to `CHECK_DIST` counts in neither."""
    picked_dirs: set[str] = set()
    for path in paths:
        reading = touch(packages, path)
        reach = reading.wide if with_dependents else reading.touched
        if reach is None:
            return list(packages)
        picked_dirs |= reach
    picked = {package.dist for package in packages if package.dir in picked_dirs}
    if with_dependents:
        picked = dependent_dists(packages, picked)
    return [package for package in packages if package.dist in picked]


def dependent_dists(packages: Sequence[Package], picked: set[str]) -> set[str]:
    """Follow runtime dependencies to their closure, then include dev readers once."""
    picked = set(picked)
    grew = True
    while grew:
        grew = False
        for package in packages:
            if package.dist not in picked and (package.requires - {CHECK_DIST}) & picked:
                picked.add(package.dist)
                grew = True
    return picked | {package.dist for package in packages
                     if (package.dev_requires - {CHECK_DIST}) & picked}


class GitError(CheckError):
    """A git call that wasn't `ok`; `answer` says whether git said no, found no repository
    or gave no answer."""

    def __init__(self, message: str, answer: git.Answer) -> None:
        super().__init__(message)
        self.answer = answer


def git_refusal(*args: str) -> gitcalls.Refusal:
    """Makes the `GitError` of a `git <args>` that wasn't `ok`."""
    def refusal(answer: git.Answer) -> GitError:
        return GitError(f"git {' '.join(args)}: {gitcalls.words(answer)}", answer)

    return refusal


def _git(root: Path, *args: str, tell_no_repo: bool = False) -> str:
    return gitcalls.read(root, *args, refusal=git_refusal(*args),
                         tell_no_repo=tell_no_repo).text


def checkout_top(root: Path) -> Path:
    """The top of the git checkout `root` is in. GitError when git names none, its
    answer's state `NO_REPO` when `root` is in no repository."""
    return Path(_git(root, "rev-parse", "--show-toplevel", tell_no_repo=True).strip())


def _names(output: str) -> list[str]:
    return [name for name in output.split("\0") if name]


def fork_point(root: Path, base: str = "main") -> str:
    """The commit where HEAD left `base`."""
    try:
        return _git(root, "merge-base", base, "HEAD").strip()
    except GitError as exc:
        if not exc.answer.answered:
            raise
        raise CheckError(f"no merge base of {base} and HEAD; pass --base REV or --full "
                         f"({exc})") from exc


def target_commit(root: Path, base: str = "main") -> str | None:
    """The commit at the tip of `base`, or None when it names no commit here."""
    try:
        return _git(root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}").strip()
    except GitError as exc:
        if not exc.answer.answered:
            raise
        return None


def changed_paths(root: Path, base: str = "main") -> list[str]:
    """Paths changed since HEAD left `base`, and in the working tree, sorted."""
    fork = fork_point(root, base)
    # --no-renames: a file moved between packages counts in both.
    diff = ("diff", "--name-only", "--no-renames", "-z")
    paths = set(_names(_git(root, *diff, fork, "HEAD")))
    paths |= set(_names(_git(root, *diff, "HEAD")))            # staged and unstaged
    paths |= set(_names(_git(root, "ls-files", "--others", "--exclude-standard", "-z")))
    return sorted(paths)


def cpu_count() -> int:
    """The CPUs this process may run on, as pytest-xdist's `-n auto` counts them; at least 1."""
    try:
        return len(os.sched_getaffinity(0)) or 1
    except (AttributeError, OSError):
        return os.cpu_count() or 1


def worker_args(env: Mapping[str, str], cpus: int | None = None) -> list[str]:
    """pytest-xdist's arguments: `-n N`, N the CPU count capped by MOXI_TEST_WORKERS.

    N is never 0, which would run the suite serially."""
    count = max(1, cpu_count() if cpus is None else cpus)
    cap = env.get(WORKERS_ENV, "").strip()
    if cap:
        if not cap.isdigit() or int(cap) < 1:
            raise CheckError(f"{WORKERS_ENV} must be a whole number of workers, 1 or more; "
                             f"it is {cap!r}")
        count = min(count, int(cap))
    return ["-n", str(count)]


def suite_bound(env: Mapping[str, str]) -> float:
    """The seconds one package's test run may take: `MOXI_TEST_SUITE_BOUND_S`, else
    `SUITE_BOUND_S`; a value that is not a finite number above 0 stops the check."""
    raw = env.get(SUITE_BOUND_ENV, "").strip()
    if not raw:
        return SUITE_BOUND_S
    try:
        bound_s = float(raw)
    except ValueError:
        bound_s = math.nan
    if not math.isfinite(bound_s) or bound_s <= 0:
        raise CheckError(f"{SUITE_BOUND_ENV} must be a number of seconds above 0; "
                         f"it is {raw!r}")
    return bound_s


#: Windows console control events by their number, as `SetConsoleCtrlHandler` reports
#: them. A handler that records one and returns False passes it on: the process keeps
#: its usual handling, so a real Ctrl-C still interrupts the check.
_CONSOLE_EVENTS = {0: "ctrl-c", 1: "ctrl-break", 2: "console-close", 5: "logoff",
                   6: "shutdown"}


def _record_console_event(events: list, code: int) -> bool:
    """Record one console control event in `events` and pass it on (False)."""
    events.append((_CONSOLE_EVENTS.get(code, f"event-{code}"), time.monotonic()))
    return False


@contextlib.contextmanager
def _console_events() -> Iterator[list]:
    """The console control events this process receives while the block runs, as
    (name, monotonic time) pairs. Windows only: elsewhere the list stays empty.
    The handler records and passes every event on, so it changes no handling."""
    events: list = []
    if sys.platform != "win32":
        yield events
        return
    import ctypes

    handler_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_uint)

    def handle(code):
        return _record_console_event(events, code)

    handler = handler_type(handle)
    kernel32 = ctypes.windll.kernel32  # noqa: B009 -- Windows only, guarded above
    add, remove = True, False
    kernel32.SetConsoleCtrlHandler(handler, add)
    try:
        yield events
    finally:
        kernel32.SetConsoleCtrlHandler(handler, remove)


def _run(cmd: Sequence[str], cwd: Path, env: Mapping[str, str], /, *,
         timeout_s: float | None = None) -> int:
    try:
        with _console_events() as events:
            try:
                if timeout_s is None:
                    return subprocess.run(list(cmd), cwd=cwd, env=dict(env)).returncode
                # Its own process group (a job on Windows), so the whole tree ends at
                # the bound.
                return proc.run(list(cmd), timeout_s=timeout_s, env=dict(env), cwd=cwd,
                                capture=False).returncode
            except KeyboardInterrupt:
                record = proc.last_interrupt()
                print(f"check: interrupted while running {cmd[0]} "
                      f"(child {record['pid'] if record else '?'}); console events "
                      f"this process received: {events or 'none'}",
                      file=sys.stderr)
                raise
    except OSError as exc:
        raise CheckError(f"could not run {cmd[0]} ({exc})") from exc


def _base_env(env: Mapping[str, str]) -> dict[str, str]:
    # `uv run` points VIRTUAL_ENV at the root's .venv; no step here may use or change it.
    return {key: value for key, value in env.items()
            if key not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")}


#: Dropped from the suites' environment: either can make the run serial, or run less
#: than the package's own configuration says; the kit's selection and durations
#: variables are the check's own to set, and the memory scope's marker names the
#: check's own scope.
SUITE_DROPPED_ENV = tuple(dict.fromkeys((
    "PYTEST_XDIST_AUTO_NUM_WORKERS",
    "PYTEST_ADDOPTS",
    *SELECTION_ENV,
    CORE_SCOPE_ENV,
    DURATIONS_ENV,
    PASSED_ENV,
    SCOPE_ENV,
)))

STATIC_STEPS = (
    "tags",
    "refs",
    "names",
    "ruff",
    "release",
    "pronouns",
    "machine",
    "times",
    "starts",
    "reads",
)


@dataclass(frozen=True)
class SuiteCommand:
    """One package suite's command, directory and complete environment."""

    argv: tuple[str, ...]
    cwd: Path
    env: Mapping[str, str]


def sync_suite_env(root: Path, env: Mapping[str, str], run: Run
                   ) -> tuple[Path, dict[str, str]] | None:
    """Sync the check environment and return its venv and suite environment."""
    base_env = _base_env(env)
    venv = root / ENV_DIR
    if run(SYNC_ARGS, root, {**base_env, "UV_PROJECT_ENVIRONMENT": str(venv)}) != 0:
        return None
    suite_env = {key: value for key, value in base_env.items()
                 if key not in SUITE_DROPPED_ENV}
    suite_env.update({"VIRTUAL_ENV": str(venv),
                      "PATH": os.pathsep.join(filter(None, [str(venv_bin(venv)),
                                                            base_env.get("PATH")]))})
    return venv, suite_env


def suite_command(package: Package, venv: Path, workers: Sequence[str],
                  suite_env: Mapping[str, str], *, browser_args: Sequence[str],
                  browser_env: Mapping[str, str], durations_file: Path,
                  selection_env: Mapping[str, str], stacks_env: Mapping[str, str]
                  ) -> SuiteCommand:
    """Build a suite exactly as the check and pre-check run it."""
    python = str(venv_program(venv, "python"))
    env = {**suite_env, **selection_env, **browser_env, TIMED_ENV: "hold",
           DURATIONS_ENV: str(durations_file), **stacks_env}
    return SuiteCommand(argv=(python, "-m", "pytest", *workers, *DIST_ARGS, *browser_args),
                        cwd=package.path, env=env)

#: pytest's exit code when it ran no test.
NO_TESTS = 5


def suite_tiers(changed: Sequence[str] | None) -> str:
    """The `TIERS_ENV` value the suites run under: every tier for a `--full` run
    (`changed` None), and none, the plain tiers with what the changed paths lift, for a
    scoped run or a pre-check part. The caller's own value never reaches a suite
    (`SUITE_DROPPED_ENV`)."""
    return "all" if changed is None else ""


#: The marker expression a browser package's suite runs with when Chromium starts: what
#: a plain run deselects (moxi_dev.testing's tiers), less the browser tier.
WITH_BROWSER = "not slow and not build and not live"

# Reader files can lift their marked install tests but never run browser tests.
_READER_MARKS = f"not browser and {WITH_BROWSER}"

#: Run in the check's environment: exits 0 when Playwright's Chromium starts, else
#: prints why on its last line of stderr.
CHROMIUM_PROBE = """\
import sys
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        playwright.chromium.launch().close()
except Exception as exc:
    said = str(exc).strip()
    print(said.splitlines()[0] if said else type(exc).__name__, file=sys.stderr)
    sys.exit(1)
"""

# Why Chromium can't start in the check's environment, or None when it starts; given the
# environment's python and the suites' environment. Tests replace it.
Probe = Callable[[Path, Mapping[str, str]], str | None]
#: The sweep of what earlier test runs left; `moxi_dev.temp.sweep` outside a test.
Sweep = Callable[[], temp.Swept]


def chromium_probe(python: Path, env: Mapping[str, str]) -> str | None:
    """Start and close Playwright's Chromium with `python`: None when it starts, else
    one line saying why it can't."""
    try:
        done = subprocess.run([str(python), "-P", "-c", CHROMIUM_PROBE], env=dict(env),
                              capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return "it did not start within 120 s"
    except OSError as exc:
        return f"could not run {python} ({exc})"
    if done.returncode == 0:
        return None
    lines = [line.strip() for line in done.stderr.splitlines() if line.strip()]
    return lines[-1] if lines else f"the probe exited {done.returncode}"


@dataclass
class Result:
    commit: str = "unknown"
    packages: list[str] | None = None
    lock: str = "not run"
    tags: str = "not run"
    refs: str = "not run"
    names: str = "not run"
    ruff: str = "not run"
    release: str = "not run"
    pronouns: str = "not run"
    machine: str = "not run"
    shown_times: str = "not run"
    starts: str = "not run"
    reads: str = "not run"
    stamps: str = "not run"
    web: str = "not run"
    sync: str = "not run"
    lint: list[tuple[str, bool]] | None = None
    #: (package, passed, seconds); passed is None under --finding when no test there
    #: carries the finding.
    suites: list[tuple[str, bool | None, float]] = field(default_factory=list)
    #: Results of sessions that ran only dependent test files.
    reader_suites: list[tuple[str, bool | None, float]] = field(default_factory=list)
    #: The reader test files the tip of the base holds and this tree lacks or holds in
    #: an older form (`page_readers.behind`), each `<package>/<file>`: they fail the check.
    behind: list[str] = field(default_factory=list)
    #: The packages whose browser tests were left out, Chromium not starting.
    no_browser: list[str] = field(default_factory=list)
    #: The packages whose test run the check ended at its bound.
    cut: list[str] = field(default_factory=list)
    #: `<package>@<commit>` for each package that stood on a line pass; None when the
    #: check read no list.
    skipped: list[str] | None = None
    #: The packages that ran only their test files that list installed modules.
    listing_only: list[str] = field(default_factory=list)
    #: How many timed tests the suites held back; None when the suites never ran.
    timed: int | None = None
    durations: durations.Summary | None = None
    delta: durations.Delta | None = None
    kept: Path | None = None             # the commit's durations record, when kept
    #: Why the check moved its tests' temp to disk or left a memory choice to the suites
    #: (`moxi_dev.temp.for_check`), None when it did neither.
    temp_why: str | None = None
    #: Whether the suites keep their temp where the caller's PYTEST_DEBUG_TEMPROOT says.
    is_temproot_given: bool = False
    #: Whether the check chose its tests' temp; False under --static, which runs none.
    is_temp_chosen: bool = True
    #: (package, root, why) for each suite whose temp was in memory after all.
    temp_in_memory: list[tuple[str, str, str | None]] = field(default_factory=list)
    #: The memory scope's field (`moxi_dev.scope`): what the scope held, how it ended,
    #: or why there was none.
    memory: str = "not run"
    #: `K/2` under `--part`, None otherwise.
    part: str | None = None
    seconds: float = 0.0
    code: int = 0

    def temp_text(self) -> str:
        """The summary's temp field."""
        if not self.is_temp_chosen:
            return "temp not run"
        notes = [self.temp_why] if self.temp_why else []
        if self.temp_in_memory:
            count = len(self.temp_in_memory)
            roots = ", ".join(sorted({root for _, root, _ in self.temp_in_memory}))
            text = f"{count} suite{'' if count == 1 else 's'} in memory at {roots}"
            whys = sorted({why for _, _, why in self.temp_in_memory if why})
            notes.append(text + (": " + "; ".join(whys) if whys else ""))
        word = temp.TEMPROOT_ENV if self.is_temproot_given else temp.DISK
        return f"temp {word}" + (f" ({'; '.join(notes)})" if notes else "")

    def timing(self) -> str:
        if self.durations is None:
            return "durations none"
        summary = self.durations
        text = (f"durations {summary.total:.1f}s, slowest 5% "
                f"{round(summary.slowest_share * 100)}%")
        delta = self.delta
        if delta is None:
            return text + ", delta none"
        text += f", delta {delta.seconds:+.1f}s vs {delta.commit[:12]}"
        return text if delta.whole else text + f" ({', '.join(delta.packages)})"

    def lint_text(self) -> str:
        """The summary's lint result: `not run`, `none` when no package had a command,
        `pass`, or `fail` with the packages that failed."""
        if self.lint is None:
            return "not run"
        if not self.lint:
            return "none"
        failed = [name for name, ok in self.lint if not ok]
        return f"fail ({', '.join(failed)})" if failed else "pass"

    def line(self) -> str:
        names = "unknown" if self.packages is None else ", ".join(self.packages) or "none"
        word = {True: "pass", False: "fail", None: "none"}
        suites = ", ".join(f"{name} {word[ok]} {secs:.1f}s"
                           + (" listing files only" if name in self.listing_only else "")
                           + (" without its browser tests" if name in self.no_browser else "")
                           + (" ended at its bound" if name in self.cut else "")
                           for name, ok, secs in self.suites) or "no suites run"
        if self.timed is None:
            timed = "not run"
        else:
            timed = f"held {self.timed}" if self.timed else "none"
        skipped = ("" if self.skipped is None else
                   f"skipped {', '.join(self.skipped) or 'none'} | ")
        reader_results = ", ".join(
            f"{name} {word[ok]} {secs:.1f}s"
            + (" ended at its bound" if name in self.cut else "")
            for name, ok, secs in self.reader_suites)
        reader_text = f"readers: {reader_results} | " if reader_results else ""
        if self.behind:
            reader_text += f"behind: {', '.join(self.behind)} | "
        part = f"part {self.part} | " if self.part else ""
        return (f"moxi-dev check: commit {self.commit} | packages: {names} | {part}{skipped}"
                f"lock {self.lock} | tags {self.tags} | refs {self.refs} | "
                f"names {self.names} | ruff {self.ruff} | "
                f"release {self.release} | pronouns {self.pronouns} | "
                f"machine {self.machine} | times {self.shown_times} | reads {self.reads} | "
                f"stamps {self.stamps} | "
                f"web {self.web} | sync {self.sync} | starts {self.starts} | "
                f"lint {self.lint_text()} | {suites} | {reader_text}"
                f"timed {timed} | {self.timing()} | "
                f"{self.temp_text()} | memory {self.memory} | "
                f"total {self.seconds:.1f}s | exit {self.code}")


#: The receipt's format (`Receipt`).
RECEIPT_FORMAT = 1
#: pytest's exit codes of a session that ran to its end: passed, failed, no test.
ENDED = (0, 1, NO_TESTS)
#: The parts `--part` takes: `K/2`, K 1 or 2.
PARTS = 2
_PART = re.compile(r"([0-9]+)/([0-9]+)")


def part_of(raw: str) -> tuple[int, int]:
    """The one-based part `--part` names, `K/2` with K 1 or 2; CheckError for any other
    form, with the reason."""
    found = _PART.fullmatch(raw.strip())
    k, n = (int(found.group(1)), int(found.group(2))) if found else (0, 0)
    if n != PARTS or not 1 <= k <= n:
        raise CheckError(f"--part takes K/{PARTS} with K from 1 to {PARTS}; it is {raw!r}")
    return k, n


#: The common steps a receipt gives the status of, by the summary's own words.
RECEIPT_STEPS = ("lock", "tags", "refs", "names", "ruff", "release", "pronouns", "machine",
                 "shown_times", "starts", "reads", "stamps", "web", "sync")


@dataclass
class Receipt:
    """What one part of a check (`--part K/2`) ran, kept as JSON at `path` (module doc,
    The receipt). Each `write` replaces the file whole, so a kill in the middle of one
    leaves the last one standing."""

    path: Path
    tip: str
    base: str
    part: tuple[int, int]
    packages: list[str]
    #: Each session's entry, listed from the full plan before the first runs; None until
    #: the plan is made.
    sessions: list[dict] | None = None

    def body(self, result: Result) -> dict:
        steps = {name: getattr(result, name) for name in RECEIPT_STEPS}
        steps["lint"] = result.lint_text()
        return {"format": RECEIPT_FORMAT, "tip": self.tip, "base": self.base,
                "part": "/".join(map(str, self.part)), "packages": list(self.packages),
                "steps": steps, "complete": self.is_complete(),
                "sessions": self.sessions}

    def is_complete(self) -> bool:
        """Whether every session of the plan ran to its end (pytest's exit 0, 1 or 5) and
        said what it collected, every xdist worker agreeing, and ran every test it
        selected."""
        if self.sessions is None:
            return False
        return all(one["exit"] in ENDED and one["digest"] is not None and one["agree"]
                   and one["ran"] is not None and one["ran"] == one["selected"]
                   for one in self.sessions)

    def write(self, result: Result) -> None:
        """Replace the receipt with what `result` holds now; CheckError when it can't be
        written."""
        text = json.dumps(self.body(result), indent=1, sort_keys=True) + "\n"
        part = self.path.with_name(f"{self.path.name}.{os.getpid()}.part")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            part.write_text(text, encoding="utf-8")
            os.replace(part, self.path)
        except OSError as exc:
            with contextlib.suppress(OSError):
                part.unlink()
            raise CheckError(f"could not write the receipt {self.path} ({exc})") from exc


def _clear_receipt(path: Path) -> None:
    """Remove what an earlier run left at the receipt's `path`, so that a check that ends
    before its first write leaves no receipt that reads complete; CheckError when it
    can't be removed."""
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        raise CheckError(f"could not remove the earlier receipt {path} ({exc})") from exc


def session_entry(package: Package, role: str, files: Sequence[str],
                  selector: Mapping[str, object], browser: str | None) -> dict:
    """A receipt's entry for one session before it runs: what it is and how it selects;
    its collection and exit read None until it ends."""
    return {"package": package.dir, "role": role,
            "files": sorted(PurePath(one).as_posix() for one in files),
            "selector": dict(selector), "browser": browser,
            "collected": None, "digest": None, "selected": None, "ran": None,
            "omitted": {}, "agree": True, "empty": False, "exit": None, "cut": False}


def empty_half(found: Mapping[str, object] | None, part: tuple[int, int] | None,
               held: Sequence[str] = ()) -> bool:
    """Whether a run's collection (`durations.load_part`) proves that `part` of it holds
    no test: the run's part, none selected, and either a collection of one test or more
    where the stride of K/N gives none, or an empty collection in a run that `held` one
    timed test or more (`durations.load_held`), the hold having taken every test."""
    if found is None or part is None or not found.get("agree"):
        return False
    collected, selected = found.get("collected"), found.get("selected")
    k, n = part
    if isinstance(collected, bool) or not isinstance(collected, int) or selected != 0 \
            or found.get("part") != f"{k}/{n}" or found.get("digest") is None:
        return False
    if collected == 0:
        return bool(held)
    return collected > 0 and len(range(k - 1, collected, n)) == 0


def _commit(root: Path) -> str:
    commit = _git(root, "rev-parse", "--short=12", "HEAD").strip()
    dirty = _git(root, "status", "--porcelain", "-z").strip("\0")
    return commit + ("+dirty" if dirty else "")


def check_findings(findings: Sequence[str]) -> list[str]:
    """The findings `--finding` names, each `L<n>`; CheckError for any other."""
    bad = [name for name in findings if not FINDING_NAME.fullmatch(name)]
    if bad:
        raise CheckError(f"--finding takes a finding as L<n>; {', '.join(map(repr, bad))} "
                         f"is not one")
    return list(dict.fromkeys(findings))


def _sweep() -> temp.Swept:
    """The sweep of what earlier test runs left (`moxi_dev.temp.sweep`), in a check that
    is not nested in a test."""
    return temp.sweep()


def _swept(sweep: Sweep) -> None:
    removed = sweep().line()
    if removed:
        print(f"moxi-dev check: {removed}", flush=True)


def temp_env(env: Mapping[str, str]) -> tuple[dict[str, str], str | None, bool]:
    """The check's environment with its tests' temp kept on disk
    (`moxi_dev.temp.for_check`), the reason it gives, and whether the suites keep their
    temp where the caller's PYTEST_DEBUG_TEMPROOT says. A bad MOXI_TEST_TEMP raises
    CheckError."""
    try:
        checked, why = temp.for_check(env)
        given = temp.choose(checked).source == temp.BY_TEMPROOT
    except temp.TempError as exc:
        raise CheckError(str(exc)) from exc
    return checked, why, given


#: The signals that end the check as an interrupt does, so a package's run under way is
#: ended with its tree before the check exits: Python's default for each ends the
#: process at once, leaving the run, in a process group of its own, running.
END_SIGNALS = tuple(getattr(signal, name) for name in ("SIGTERM", "SIGHUP", "SIGBREAK")
                    if hasattr(signal, name))


def _ended_by(signum: int, frame: object) -> None:
    raise SystemExit(128 + signum)


@contextlib.contextmanager
def _signals_end_the_check() -> Iterator[None]:
    """While the check runs, a signal of `END_SIGNALS` raises `SystemExit` (128 plus its
    number) in it, as Ctrl-C raises KeyboardInterrupt, and each handler it replaced is put
    back after. Only a signal still at its default is taken: one the check was started
    ignoring (as nohup leaves SIGHUP) stays ignored, and one with a handler of its own,
    Python's or not, keeps it. Off the main thread, where Python takes no handler,
    nothing changes."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    taken = [one for one in END_SIGNALS if signal.getsignal(one) == signal.SIG_DFL]
    replaced = {}
    try:
        for one in taken:
            replaced[one] = signal.signal(one, _ended_by)
        yield
    finally:
        for one, handler in replaced.items():
            signal.signal(one, handler)


def check(root: Path, *, full: bool = False, base: str | None = None,
          target: str | None = None,
          finding: Sequence[str] = (), static: bool = False,
          named: Sequence[str] = (), left_out: Sequence[str] = (),
          test_files: Sequence[str] = (), left_out_files: Sequence[str] = (),
          with_dependents: bool = False, packages: Sequence[str] = (),
          part: tuple[int, int] | None = None, receipt: Path | None = None,
          env: Mapping[str, str] | None = None, run: Run | None = None,
          plan: Plan | None = None, probe: Probe | None = None,
          sweep: Sweep | None = None) -> Result:
    """Run the check's steps on the workspace at `root`; the result holds the exit code.
    The default scoped check runs the touched suites and the dependent files that read
    them. With `with_dependents` it runs the touched suites and their dependents' suites
    (`pick`). With `static`, run only the
    whole-tree static steps (`_Steps.static`), which start no test, so it chooses no temp
    and sweeps nothing. `target` names the tip the change lands on, where that isn't
    `base`'s. `named` checks exactly those packages (`--package`), `left_out`
    every package it would otherwise take but those (`--leave-out`); give at most one of
    them. `test_files` runs only those test files of the one package `named` names
    (`--test-file`), `left_out_files` all of its files but those (`--leave-out-test-file`);
    give at most one of them. With `packages`, keep only those folders of the pick, a
    name it doesn't pick being a `CheckError`, and run only the package steps; this is
    the merge queue's `--with-dependents --package` mode. With `part` (`--part K/2`),
    every suite and session of dependent files keeps that part of its tests, nothing
    stands on a line pass or keeps a durations record, and the `receipt` file says what
    ran (module doc, The receipt)."""
    if (part is None) != (receipt is None):
        raise ValueError("a part and its receipt go together")
    env = os.environ if env is None else env
    run = run or _run
    plan = plan or lint.plan
    probe = probe or chromium_probe
    sweep = sweep or _sweep
    started = time.monotonic()
    result = Result(is_temp_chosen=not static,
                    part=None if part is None else "/".join(map(str, part)))
    kept: Receipt | None = None
    with _signals_end_the_check():
        try:
            if receipt is not None:
                _clear_receipt(receipt)
            if not static:
                env, result.temp_why, result.is_temproot_given = temp_env(env)
                _swept(sweep)
            findings = check_findings(finding)
            result.commit = _commit(root)
            members = load_workspace(root)
            if static:
                result.packages = []
                steps = _Steps(root, members, (), env, run, plan, result, probe=probe)
                result.code = 0 if steps.static() else 1
                result.seconds = time.monotonic() - started
                return result
            if packages and (named or left_out or test_files or left_out_files):
                raise CheckError("picked packages cannot be combined with a manual selection")
            given = chosen_packages(members, named) if named else None
            file_args = []
            if test_files or left_out_files:
                if given is None or len(given) != 1:
                    raise CheckError("--test-file and --leave-out-test-file need exactly "
                                     "one --package")
                file_args = test_file_args(given[0], test_files, left_out_files)
            dropped = set()
            if left_out:
                dropped = {package.dist for package
                           in chosen_packages(members, left_out, "--leave-out")}
            workers = worker_args(env)
            bound_s = suite_bound(env)
            changed = None if full else changed_paths(root, base or "main")
            if given is not None:
                chosen = given
            else:
                chosen = (list(members) if changed is None
                          else pick(members, changed, with_dependents=with_dependents))
                chosen = [package for package in chosen if package.dist not in dropped]
            if packages:
                chosen = only_named(chosen, packages)
            result.packages = [package.dir for package in chosen]
            if part is not None and receipt is not None:
                planned = Receipt(receipt, tip=_git(root, "rev-parse", "HEAD").strip(),
                                  base=_git(root, "rev-parse", "--verify",
                                            f"{base or 'main'}^{{commit}}").strip(),
                                  part=part, packages=list(result.packages))
                planned.write(result)
                kept = planned
            standing: Mapping[str, passes.Standing] = {}
            listed: Mapping[str, tuple[str, ...]] = {}
            if (changed is not None and not findings and not packages and given is None
                    and PASSED_ENV in env and part is None):
                standing, listed = _standing(root, env[PASSED_ENV], base or "main",
                                             chosen, members, result)
            steps = _Steps(root, members, workers, env, run, plan, result,
                           changed=changed, findings=findings, base=base or "main",
                           target=target,
                           file_args=file_args,
                           add_readers=(changed is not None
                                        and not (with_dependents or named or left_out
                                                 or packages or findings or file_args)),
                           with_dependents=with_dependents, is_named=given is not None,
                           probe=probe, suite_bound_s=bound_s,
                           sweep=lambda: _swept(sweep), standing=standing, listing=listed,
                           part=part, receipt=kept)
            if steps.all(chosen, whole_tree=not packages):
                result.code = 0
            else:
                # When the only failures are runs ended at their bound, the machine
                # failed, not the tree: moxi's "try again later".
                result.code = codes.TEMPFAIL if steps.is_bound_only else 1
        except CheckError as exc:
            print(f"moxi-dev check: {exc}", file=sys.stderr, flush=True)
            result.code = 2
        finally:
            if not static:
                _swept(sweep)
            if kept is not None:
                try:
                    kept.write(result)
                except CheckError as exc:
                    print(f"moxi-dev check: {exc}", file=sys.stderr, flush=True)
                    result.code = 2
        result.seconds = time.monotonic() - started
        return result


def _standing(root: Path, text: str, base: str, chosen: Sequence[Package],
              members: Sequence[Package], result: Result
              ) -> tuple[dict[str, passes.Standing], dict[str, tuple[str, ...]]]:
    """The picked packages that stand on rounds' list `text`, and the listing test files
    each that stands on a pass at an earlier commit still runs (`passes.judge`), each
    said in a line and recorded in the result's `skipped`."""
    try:
        given = passes.parse_list(text)
    except passes.ListError as exc:
        raise CheckError(f"{PASSED_ENV}: {exc}") from exc
    result.skipped = []
    if not given or not chosen:
        return {}, {}
    if passes.dirty(root):
        print("moxi-dev check: the worktree has changes, so nothing is skipped", flush=True)
        return {}, {}
    tip = _git(root, "rev-parse", "HEAD").strip()
    stands, listed = passes.judge(root, tip, fork_point(root, base), given, chosen, members,
                                  say=lambda text: _say(f"moxi-dev check: {text}"))
    for name, found in stands.items():
        files = len(listed.get(name, ()))
        if found.how == "tip":
            tail = "skipped whole"
        elif files:
            tail = (f"its suite is skipped but for {files} test "
                    f"{'file that lists' if files == 1 else 'files that list'} installed "
                    f"modules")
        else:
            tail = "its suite is skipped"
        print(f"moxi-dev check: {found.reason(tip)}; {tail}", flush=True)
        result.skipped.append(f"{name}@{found.commit[:12]}")
    return stands, listed


def only_named(chosen: Sequence[Package], names: Sequence[str]) -> list[Package]:
    """The packages of `chosen` whose folder under `packages/` is one of `names`, in
    `chosen`'s order. A name `chosen` doesn't hold is a `CheckError`: `--package` names
    a package of the pick the job that runs it read from the same commit and base."""
    picked = {package.dir for package in chosen}
    for name in names:
        if name not in picked:
            raise CheckError(f"--package {name}: the change does not pick it")
    return [package for package in chosen if package.dir in names]


def stacks_said(written: int, stacks_dir: Path) -> str:
    """The cut line's last part: how many of the run's processes wrote their stacks into
    `stacks_dir` at the stacks time."""
    if written == 0:
        return "none of its processes wrote its stacks"
    if written == 1:
        return f"the one process still running then wrote its stacks to {stacks_dir}"
    return f"the {written} processes still running then wrote their stacks to {stacks_dir}"


@dataclass
class _Steps:
    root: Path
    packages: Sequence[Package]
    workers: Sequence[str]
    check_env: Mapping[str, str]
    run: Run
    plan: Plan
    result: Result
    changed: Sequence[str] | None = None      # None: --full
    findings: Sequence[str] = ()
    base: str = "main"
    target: str | None = None                 # --target; None: the tip of `base`
    file_args: Sequence[str] = ()             # --test-file, --leave-out-test-file
    add_readers: bool = False
    with_dependents: bool = False
    #: Whether `--package` named the packages: the web step then reads no changed paths.
    is_named: bool = False
    probe: Probe = chromium_probe
    suite_bound_s: float = SUITE_BOUND_S
    sweep: Callable[[], None] = lambda: None
    #: The picked packages that stand on a line pass (`passes.standings`): none of them
    #: is linted, and only those in `listing` run a suite.
    standing: Mapping[str, passes.Standing] = field(default_factory=dict)
    #: The test files that list installed modules of each package standing on a pass at
    #: an earlier commit: its suite runs those files alone.
    listing: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    #: Whether the check failed only for packages whose test run it ended at their bound
    #: (`cut`): set by `all` once the suites have run, False otherwise.
    is_bound_only: bool = False
    #: `--part K/2`: the part of each session's tests this check runs, None for all.
    part: tuple[int, int] | None = None
    #: The receipt `--receipt` keeps, written as the sessions are planned and end.
    receipt: Receipt | None = None

    def all(self, chosen: Sequence[Package], *, whole_tree: bool = True) -> bool:
        """The lock, the tags, the stamps, the sync, the lint and the suites, recorded in
        the result; True when all passed. Outside `--full` a failed static step stops the
        check before the stamps, and a failed lint before the suites; a step it never
        reaches reads `not run`. A reader test the tip of the base holds and this tree
        lacks, or holds in an older form (`main_readers`), stops the check before the
        suites, and the tip is read again after them. Without `whole_tree` (`--package`)
        the lock, the static steps, the stamps and the web compare are left out and read
        `not run`. Once the
        suites have run it sets `is_bound_only`: every failure was a package's run ended
        at its bound."""
        root, run, result = self.root, self.run, self.result
        full = self.changed is None
        env = _base_env(self.check_env)
        ok = True
        if whole_tree:
            ok = run(["uv", "lock", "--check"], root, env) == 0
            result.lock = "pass" if ok else "fail"
            if not ok:
                return False
            ok = self.static()
            if not ok and not full:
                if not chosen:
                    result.stamps = result.web = result.sync = "skipped"
                    return False
                print("moxi-dev check: a static step failed, so the check stops before "
                      "the packages' steps", flush=True)
                return False
            if not _stamps(root, chosen, result):
                return False
        if not chosen:
            result.web = result.sync = "skipped"
            return ok
        changed = None if self.is_named else self.changed
        if whole_tree and not _web(root, env, run, result, changed=changed, full=full):
            return False
        synced = self.sync()
        if synced is None:
            return False
        venv, suite_env = synced
        result.lint = []
        for package in chosen:
            if package.dir not in self.standing:
                ok = self.lint(package, venv, suite_env) and ok
        if not ok and not full:
            print("moxi-dev check: a package's import rules failed, so the check runs no "
                  "tests", flush=True)
            return False
        running = [package for package in chosen
                   if package.dir not in self.standing or package.dir in self.listing]
        added: dict[str, list[readers.File]] = {}
        if self.add_readers and self.changed:
            if not self.main_readers(chosen):
                print("moxi-dev check: the tip of the base holds a reader test this tree "
                      "lacks or holds in an older form, so the check runs no tests",
                      flush=True)
                return False
            for one in page_readers.every(root, self.packages, chosen, self.changed,
                                          base=self.base):
                added.setdefault(one.package, []).append(one)
        passed = self.suites(running, venv, suite_env, added=added)
        ok = (self.main_readers(chosen) if self.add_readers and self.changed else True) and ok
        failed = {name for name, suite_ok, _ in (*result.suites, *result.reader_suites)
                  if suite_ok is False}
        # Under --full a failed static step or lint lets the suites run with ok False.
        self.is_bound_only = (ok and not passed and bool(result.cut)
                              and failed <= set(result.cut))
        return passed and ok

    def main_readers(self, chosen: Sequence[Package]) -> bool:
        """Say each browser test file the tip of the base holds that reads what the
        change changed and that this tree lacks or holds in an older form
        (`page_readers.behind`); False when there is one. A tip that can't be read here
        is said, and fails nothing."""
        tip = self.target or self.base
        found, why = page_readers.behind(self.root, self.packages, chosen, self.changed or (),
                                         base=self.base, target=self.target)
        if why is not None:
            print(f"moxi-dev check: the reader tests {tip} holds were not compared: {why}",
                  flush=True)
        for one in found:
            print(one.said(tip), flush=True)
        self.result.behind = [f"{one.package}/{one.file}" for one in found]
        return not found

    def sync(self) -> tuple[Path, dict[str, str]] | None:
        """Sync the check's own environment, `ENV_DIR` under the root, with every package,
        extra and group (`sync_suite_env`), recorded in the result; the environment and the
        lint's and suites' variables for it, or None when the sync failed."""
        synced = sync_suite_env(self.root, self.check_env, self.run)
        self.result.sync = "pass" if synced is not None else "fail"
        return synced

    def static(self) -> bool:
        """The tag, comment-reference, naming, Ruff, release, pronoun, machine-text,
        shown-time and read steps over the whole tree, each run after a failure; True
        when all passed."""
        ok = True
        for name in STATIC_STEPS:
            ok = self.static_step(name) and ok
        return ok

    def static_step(self, name: str) -> bool:
        """Run one name in `STATIC_STEPS`; True when it passed."""
        methods = {
            "machine": self.machine,
            "names": self.names,
            "pronouns": self.pronouns,
            "reads": self.reads,
            "refs": self.references,
            "release": self.release,
            "ruff": self.ruff,
            "starts": self.starts,
            "tags": self.tags,
            "times": self.times,
        }
        if name not in methods:
            raise CheckError(f"unknown static step {name!r}")
        return methods[name]()

    def selection_env(self, work: Path) -> dict[str, str]:
        """The kit's variables for what the suites run besides the plain run."""
        env = {}
        if self.changed is None:
            env[TIERS_ENV] = suite_tiers(None)
        else:
            listed = work / "changed-paths"
            listed.write_text("".join(path + "\0" for path in self.changed),
                              encoding="utf-8")
            env[CHANGED_ENV] = str(listed)
        if self.findings:
            env[FINDING_ENV] = ",".join(self.findings)
        if self.part is not None:
            env[PART_ENV] = "/".join(map(str, self.part))
        return env

    def suites(self, chosen: Sequence[Package], venv: Path,
               suite_env: Mapping[str, str], *,
               added: Mapping[str, Sequence[readers.File]]) -> bool:
        """The picked suites, then the dependent files, with every timed test held back;
        True when every suite passed (and, under --finding, some package had a test that
        carries it, or held one)."""
        run, result = self.run, self.result
        work = self.root / RUN_DIR
        work.mkdir(parents=True, exist_ok=True)
        env = {**suite_env, **self.selection_env(work)}
        # This process launches every suite: publish the run's real places before
        # the first suite starts, so its pytest process and every worker and child
        # inherit them. The suite's own arm keeps a set already published.
        if (published := publish_real_places()) is not None:
            env[REAL_PLACES_ENV] = published
        ok, ran = True, False
        # Each package's (passed, tests); passed None: it ran nothing.
        runs: dict[str, tuple[bool | None, dict | None]] = {}
        result.timed = 0
        drawing = [package for package in self.packages
                   if any(_is_browser_file(package, one.file)
                          for one in added.get(package.dir, ()))]
        browsers = self.browsers([*chosen, *drawing], venv, suite_env)
        order = [*chosen, *(p for p in self.packages if p.dir in added)]
        if self.receipt is not None:
            # Listed whole before the first session runs: a run cut in the middle leaves
            # a receipt that reads incomplete.
            self.receipt.sessions = [self.planned(package, added.get(package.dir, ()),
                                                  browsers) for package in order]
            self.receipt.write(result)
        for at, package in enumerate(order):
            reader_files = added.get(package.dir, ())
            where = work / f"{package.dir}.durations.json"
            where.unlink(missing_ok=True)
            journal = durations_journal(where)
            for stale in durations_journals(where):
                stale.unlink(missing_ok=True)
            journal.unlink(missing_ok=True)
            stacks_dir = work / f"{package.dir}.stacks"
            shutil.rmtree(stacks_dir, ignore_errors=True)
            began = time.monotonic()
            args, extra = browsers.get(package.dir, ((), {}))
            runs_browser = False
            if reader_files:
                args, extra, runs_browser = self.reader_plan(package, reader_files,
                                                             browsers)
            command = suite_command(
                package, venv,
                self.workers if reader_files and not runs_browser else self.suite_workers(package),
                suite_env,
                browser_args=args,
                browser_env=extra,
                durations_file=where,
                selection_env=env,
                stacks_env=self.stacks_env(stacks_dir),
            )
            files = self.listing.get(package.dir) if package.dir in self.standing else None
            if files:
                result.listing_only.append(package.dir)
            if reader_files:
                for one in reader_files:
                    why = ", ".join(f"{reason.package} via {reason.via}" for reason in one.reads)
                    print(f"moxi-dev check: reader {package.dir}/{one.file} reads {why}",
                          flush=True)
                files = _test_paths([one.file.removeprefix("tests/") for one in reader_files])
            code: int | None
            try:
                code = run([*command.argv, *self.file_args, *(files or ())], command.cwd,
                           command.env,
                           timeout_s=self.suite_bound_s)
            except subprocess.TimeoutExpired:
                code = None
                found = durations_journals(where)
                self.cut(package, stacks_dir, found[-1] if found else journal)
            else:
                shutil.rmtree(stacks_dir, ignore_errors=True)
            self.sweep()
            chosen_temp = durations.load_temp(where) or {}
            if chosen_temp.get("is_in_memory"):
                result.temp_in_memory.append((package.dir, str(chosen_temp.get("root")),
                                              chosen_temp.get("why")))
            tests = durations.load_run(where)
            held = durations.load_held(where)
            found = durations.load_part(where) if self.part is not None else None
            passed: bool | None = code == 0
            if self.findings and tests is None and code in (0, NO_TESTS):
                print(f"moxi-dev check: {package.dir}: its tests don't load "
                      f"moxi_dev.testing, so --finding can't choose them", flush=True)
                passed = False
            elif code == NO_TESTS and (self.findings or held or files
                                       or empty_half(found, self.part, held)):
                passed = None
            suite_results = result.reader_suites if reader_files else result.suites
            suite_results.append((package.dir, passed, time.monotonic() - began))
            ok = ok and passed is not False
            ran = ran or passed is True
            if not files:
                # A run of some files is no record of the package's suite.
                runs[package.dir] = (passed, tests)
            result.timed += len(held)
            if self.receipt is not None and self.receipt.sessions is not None:
                self.ended(self.receipt.sessions[at], code, found, held)
                self.receipt.write(result)
        if self.findings and not ran and ok:
            names = ", ".join(self.findings)
            if result.timed:
                # Every test that carries a finding here is timed: found, and left to
                # `moxi-dev timed`.
                flags = " ".join(f"--finding {name}" for name in self.findings)
                whose = "its" if len(self.findings) == 1 else "their"
                print(f"moxi-dev check: {names}: {whose} tests are timed; "
                      f"moxi-dev timed {flags} runs them", flush=True)
            else:
                # A test in a dependent of the touched packages is picked only with the
                # dependents.
                wider = ("" if self.changed is None or self.with_dependents
                         else "; a test in a package that depends on them needs "
                              "--with-dependents")
                print(f"moxi-dev check: no test in {', '.join(p.dir for p in chosen)} "
                      f"carries {names}{wider}", flush=True)
                ok = False
        timed = {name: (passed, durations.PackageRun(
                     tiers=durations.tiers_of(tests, full=self.changed is None),
                     tests=tests))
                 for name, (passed, tests) in runs.items() if tests is not None}
        self.timings({name: one for name, (_, one) in timed.items()},
                     {name: one for name, (passed, one) in timed.items() if passed})
        return ok

    def reader_plan(self, package: Package, reader_files: Sequence[readers.File],
                    browsers: Mapping[str, tuple[Sequence[str], Mapping[str, str]]]
                    ) -> tuple[Sequence[str], Mapping[str, str], bool]:
        """A reader session's pytest arguments, kit variables and whether its browser
        tests run: as its suite would when a picked file draws a changed page or
        declaration and Chromium starts, without them otherwise. The one place both
        `suites` and `planned` read, so a receipt says what the session runs."""
        drawing = any(_is_browser_file(package, one.file) for one in reader_files)
        if drawing and package.dir not in self.result.no_browser:
            args, extra = browsers.get(package.dir, ((), {}))
            return args, extra, True
        return ("-m", _READER_MARKS), {LEAVE_OUT_ENV: "browser"}, False

    def planned(self, package: Package, reader_files: Sequence[readers.File],
                browsers: Mapping[str, tuple[Sequence[str], Mapping[str, str]]]) -> dict:
        """A receipt's entry for a session the plan holds (`session_entry`): its package,
        role, files and the selection it runs under, and whether its browser tests run."""
        if reader_files:
            role, files = "readers", [one.file for one in reader_files]
            args, extra, runs_browser = self.reader_plan(package, reader_files, browsers)
            marks = args[1] if len(args) == 2 else None
            browser = "run" if runs_browser else None
        else:
            args, extra = browsers.get(package.dir, ((), {}))
            role, files = "suite", list(self.file_args)
            marks = args[1] if len(args) == 2 else None    # None: the package's own -m
            browser = (None if not package.browser
                       else "left out" if package.dir in self.result.no_browser else "run")
        left_out = sorted(one for one in extra.get(LEAVE_OUT_ENV, "").split(",") if one)
        selector = {"changed": self.changed is not None, "findings": list(self.findings),
                    "leave_out": left_out, "marks": marks,
                    "part": "/".join(map(str, self.part or (1, 1))),
                    "tiers": suite_tiers(self.changed) or "plain", "timed": "hold"}
        return session_entry(package, role, files, selector, browser)

    def ended(self, entry: dict, code: int | None, found: Mapping[str, object] | None,
              held: Sequence[str] = ()) -> None:
        """Complete a receipt's `entry` for a session that ended with `code` (None: cut at
        its bound), from what its run said of its collection (`durations.load_part`) and
        the timed tests it held back (`durations.load_held`)."""
        entry.update(exit=code, cut=code is None)
        if found is not None:
            entry.update({name: found.get(name) for name in
                          ("collected", "digest", "selected", "ran", "omitted", "agree")})
            entry["empty"] = empty_half(found, self.part, held)

    def suite_workers(self, package: Package) -> list[str]:
        """The `-n N` of a package's session: the check's N, at most `BROWSER_WORKERS`
        when its browser tests run in it and its declared tooling starts a Chromium in
        each worker."""
        if package.declares_browser and package.dir not in self.result.no_browser:
            return ["-n", str(min(int(self.workers[1]), BROWSER_WORKERS))]
        return list(self.workers)

    def stacks_env(self, stacks_dir: Path) -> dict[str, str]:
        """The kit's variables that have each process of a package's run write its stacks
        `STACKS_LEAD_S` before the run's bound (at most half the bound), and end the run
        when this process is gone."""
        bound_s = self.suite_bound_s
        at = time.time() + max(bound_s - STACKS_LEAD_S, bound_s / 2)
        return {STACKS_ENV: str(stacks_dir), STACKS_AT_ENV: f"{at:.3f}",
                PARENT_PID_ENV: str(os.getpid())}

    def cut(self, package: Package, stacks_dir: Path, journal: Path) -> None:
        """Say that a package's run was ended at its bound, and where its processes'
        stacks and partial test evidence are; record it in the result."""
        self.result.cut.append(package.dir)
        written = []
        if stacks_dir.is_dir():
            for path in sorted(stacks_dir.iterdir()):
                try:
                    if path.stat().st_size:
                        written.append(path)
                    else:
                        path.unlink()
                except OSError:
                    continue
        records = []
        if journal.is_file():
            for line in journal.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(record, dict):
                    records.append(record)
        failed = [record for record in records if record.get("outcome") == "failed"]
        if failed:
            print(f"moxi-dev check: {package.dir}: failed phases recorded before the "
                  f"cut in {journal}:", flush=True)
            for record in failed:
                failure = str(record.get("failure") or "failure text unavailable")
                print(f"{record.get('nodeid', 'unknown')} "
                      f"[{record.get('phase', 'unknown')}]\n{failure}", flush=True)
        longest = sorted(records, key=lambda one: float(one.get("elapsed_s", 0)),
                         reverse=True)[:5]
        if longest:
            phases = ", ".join(
                f"{one.get('nodeid', 'unknown')} [{one.get('phase', 'unknown')}] "
                f"{float(one.get('elapsed_s', 0)):g} s" for one in longest)
            print(f"moxi-dev check: {package.dir}: longest completed phases before the "
                  f"cut: {phases}", flush=True)
        where = stacks_said(len(written), stacks_dir)
        print(f"moxi-dev check: {package.dir}: its tests ran past their "
              f"{self.suite_bound_s:g} s bound, so the check ended the run and every "
              f"process under it and fails the package; {where}", flush=True)

    def browsers(self, chosen: Sequence[Package], venv: Path, suite_env: Mapping[str, str]
                 ) -> dict[str, tuple[Sequence[str], Mapping[str, str]]]:
        """For each picked package whose tests drive a browser, the pytest arguments and
        kit variables its pass takes (`browser_plans`)."""
        plans, left_out = browser_plans(chosen, venv, suite_env, self.probe, "check")
        self.result.no_browser.extend(left_out)
        return plans

    def timings(self, every: Mapping[str, durations.PackageRun],
                  passed: Mapping[str, durations.PackageRun]) -> None:
        """The summary of every suite's durations, the commit's record of those that
        passed, and the delta against main (`moxi_dev.durations`)."""
        result = self.result
        if not every:
            return
        result.durations = durations.summarize(every)
        try:
            records_dir = durations.records_dir(self.root)
        except durations.DurationsError as exc:
            print(f"moxi-dev check: durations: keeping no record, and no delta ({exc})",
                  file=sys.stderr, flush=True)
            return
        if records_dir is None:
            return
        clean = not result.commit.endswith("+dirty")
        # A part's times are half a suite's: no record and no delta (module doc).
        whole = not self.findings and not self.file_args and self.part is None
        if passed and clean and whole:
            head = _git(self.root, "rev-parse", "HEAD").strip()
            try:
                result.kept = durations.keep(records_dir, head, passed)
            except OSError as exc:
                # The record is a by-product; the check's own results and its line come
                # first, so a disk that refuses the write costs the record, not the run.
                print(f"moxi-dev check: durations: keeping no record for {head[:12]} "
                      f"({exc})", file=sys.stderr, flush=True)
        if whole:
            try:
                result.delta = durations.against_main(self.root, records_dir, passed,
                                                      self.base)
            except (OSError, durations.DurationsError) as exc:
                print(f"moxi-dev check: durations: no delta ({exc})", file=sys.stderr,
                      flush=True)

    def tags(self) -> bool:
        # Imported here, not at the top, as `release` is: each imports moxi-publishing,
        # which a release test's fence (moxi-dev installed without its requirements)
        # lacks, and that fence's tests import this module.
        from . import tags

        try:
            hits = tags.scan(self.root)
        except (OSError, subprocess.SubprocessError) as exc:
            raise CheckError(f"the tag check could not list the files ({exc})") from exc
        for hit in hits:
            print(f"moxi-dev check: {hit}", flush=True)
        self.result.tags = "fail" if hits else "pass"
        return not hits

    def _landing(self, fork: str) -> tuple[str | None, str]:
        """The commit at the tip the change lands on and where HEAD left it: `target`'s,
        or the base's, said when `target` or its history can't be read here or its copy
        here is older than the base."""
        if self.target is not None:
            tip = target_commit(self.root, self.target)
            left, why = None, "names no commit here"
            if tip is not None:
                try:
                    left = _git(self.root, "merge-base", tip, "HEAD").strip()
                except GitError as exc:
                    if not exc.answer.answered:
                        raise
                    why = ("shares no history with HEAD here" if exc.answer.code == 1 else
                           f"can't be compared with HEAD here ({exc.answer.said})")
            if left is not None:
                if left == fork or _git(self.root, "merge-base", left, fork).strip() != left:
                    return tip, left
                why = "is older here than --base"
            print(f"moxi-dev check: --target {self.target} {why}, so CHANGELOG lines are "
                  f"compared with --base {self.base} instead; a release cut on the target "
                  f"since then is not seen", flush=True)
        return target_commit(self.root, self.base), fork

    def release(self) -> bool:
        """The release step; where the check reads changed paths, it also compares each
        member's version and floors with the fork point's, and finds each CHANGELOG line
        that would land under a version the tip it lands on has released."""
        from . import release  # here, not at the top: see the tag step

        fork = target = target_fork = None
        if self.changed is not None:
            fork = fork_point(self.root, self.base)
            target, target_fork = self._landing(fork)
        problems, exceptions = release.audit(self.root, fork=fork, target=target,
                                             target_fork=target_fork)
        for exception in exceptions:
            print(f"moxi-dev check: {exception.member}: operating-system classifier "
                  f"exception: {exception.reason}; pointer: {exception.pointer}", flush=True)
        for problem in problems:
            print(f"moxi-dev check: {problem}", flush=True)
        self.result.release = "fail" if problems else "pass"
        return not problems

    def pronouns(self) -> bool:
        try:
            hits = pronouns.scan(self.root)
        except (OSError, subprocess.SubprocessError) as exc:
            raise CheckError(f"the pronoun check could not list the files ({exc})") from exc
        for hit in hits:
            print(f"moxi-dev check: {hit}", flush=True)
        self.result.pronouns = "fail" if hits else "pass"
        return not hits

    def machine(self) -> bool:
        try:
            hits = machine_text.scan(self.root)
        except (OSError, subprocess.SubprocessError) as exc:
            raise CheckError(f"the machine-text step could not list the files ({exc})") from exc
        except machine_text.SecretsMissing as exc:
            raise CheckError(str(exc)) from exc
        except machine_text.SetUnavailable as exc:
            raise CheckError(machine_text.unreadable(exc)) from exc
        for hit in hits:
            print(f"moxi-dev check: {hit}", flush=True)
        self.result.machine = "fail" if hits else "pass"
        return not hits

    def times(self) -> bool:
        try:
            base = self.base if self.changed is not None else None
            hits = times.scan(self.root, base) if base is not None else times.scan(self.root)
        except (OSError, subprocess.SubprocessError) as exc:
            raise CheckError(f"the shown-time step could not read the tree ({exc})") from exc
        for hit in hits:
            print(f"moxi-dev check: {hit}", flush=True)
        self.result.shown_times = "fail" if hits else "pass"
        return not hits

    def starts(self) -> bool:
        try:
            hits = starts.scan(self.root)
        except OSError as exc:
            raise CheckError(f"the starts step could not read the tree ({exc})") from exc
        for hit in hits:
            print(f"moxi-dev check: {hit}", flush=True)
        self.result.starts = "fail" if hits else "pass"
        return not hits

    def reads(self) -> bool:
        try:
            found = reads.scan(self.root)
        except (OSError, subprocess.SubprocessError) as exc:
            raise CheckError(f"the read step could not read the tree ({exc})") from exc
        for hit in found.reads:
            print(f"moxi-dev check: {hit}", flush=True)
        for line in reads.unread_lines(found.unread):
            print(f"moxi-dev check: {line}", flush=True)
        self.result.reads = "fail" if found.reads else "pass"
        return not found.reads

    def references(self) -> bool:
        try:
            hits = refs.scan(self.root)
        except (OSError, subprocess.SubprocessError) as exc:
            raise CheckError(f"the comment reference check could not read the tree ({exc})") from exc
        for hit in hits:
            print(f"moxi-dev check: {hit}", flush=True)
        self.result.refs = "fail" if hits else "pass"
        return not hits

    def names(self) -> bool:
        try:
            hits = naming.scan(self.root)
        except (OSError, subprocess.SubprocessError) as exc:
            raise CheckError(f"the naming check could not read the tree ({exc})") from exc
        for hit in hits:
            print(f"moxi-dev check: {hit}", flush=True)
        self.result.names = "fail" if hits else "pass"
        return not hits

    def ruff(self) -> bool:
        try:
            hits = ruff_check.scan(self.root)
        except (OSError, subprocess.SubprocessError) as exc:
            raise CheckError(f"ruff could not read the tree ({exc})") from exc
        for hit in hits:
            print(f"moxi-dev check: {hit}", flush=True)
        self.result.ruff = "fail" if hits else "pass"
        return not hits

    def lint(self, package: Package, venv: Path, suite_env: Mapping[str, str]) -> bool:
        """The package's lint commands, run in the check's environment; True when each
        passed. A package with none is left out of the result."""
        work = self.root / LINT_DIR / package.dir
        try:
            commands = self.plan(package.path, work, [p.path for p in self.packages])
        except lint.LintError as exc:
            print(f"moxi-dev check: lint {package.dir}: {exc}", flush=True)
            self.result.lint.append((package.dir, False))
            return False
        if not commands:
            return True
        ok = True
        for command in commands:
            print(f"moxi-dev check: lint {package.dir}: {command.what}", flush=True)
            env = {key: value for key, value in suite_env.items() if key != "PYTHONPATH"}
            if command.pythonpath:
                env["PYTHONPATH"] = os.pathsep.join(command.pythonpath)
            argv = [str(venv_program(venv, command.argv[0])), *command.argv[1:]]
            ok = self.run(argv, package.path, env) == 0 and ok
        self.result.lint.append((package.dir, ok))
        return ok


def _is_browser_file(package: Package, file: str) -> bool:
    """Whether the test file `file`, a path under `package`, holds a browser test."""
    try:
        return bool(_BROWSER_MARK.search((package.path / file).read_bytes()))
    except OSError:
        return False


def browser_plans(chosen: Sequence[Package], venv: Path, suite_env: Mapping[str, str],
                  probe: Probe, verb: str
                  ) -> tuple[dict[str, tuple[Sequence[str], Mapping[str, str]]], list[str]]:
    """For each package whose tests drive a browser, the pytest arguments and kit
    variables its session takes, and the packages whose browser tests are left out: they
    run when Playwright's Chromium starts here, and are left out, with a printed line
    from `moxi-dev <verb>`, when it can't."""
    browser = [package for package in chosen if package.browser]
    if not browser:
        return {}, []
    why = probe(venv_program(venv, "python"), suite_env)
    if why is None:
        return {package.dir: (("-m", WITH_BROWSER), {}) for package in browser}, []
    for package in browser:
        print(f"moxi-dev {verb}: {package.dir}'s browser tests are left out: "
              f"Playwright's Chromium can't start here ({why}); "
              f"`uv run playwright install chromium` installs it",
              file=sys.stderr, flush=True)
    return ({package.dir: ((), {LEAVE_OUT_ENV: "browser"}) for package in browser},
            [package.dir for package in browser])


def _stamps(root: Path, chosen: Sequence[Package], result: Result) -> bool:
    try:
        checked, problems = stamp.check_stamps(root, only=None)
    except stamp.StampError as exc:
        raise CheckError(f"the build stamps could not be checked ({exc})") from exc
    for problem in problems:
        print(f"moxi-dev check: {problem}", file=sys.stderr, flush=True)
    result.stamps = "fail" if problems else "pass" if checked else "none"
    return not problems


def _web(root: Path, env: Mapping[str, str], run: Run, result: Result, *,
         changed: Sequence[str] | None = None, full: bool = False) -> bool:
    """`npm run check` when the stamps step found a page and Node can run it here, then,
    once it passes, every web workspace's Node tests (`NODE_TESTS`) when the `changed`
    paths hold a web input (`stamp.is_input`) or the check is `full`; a failure of either
    reads `fail`. Where Node can't run, a check whose `changed` paths hold a web input or
    a built file (`stamp.is_output`) fails; one with neither, or with no changed paths
    (`--full`, `--package`), reads `skipped`."""
    if result.stamps != "pass":
        result.web = "none"
        return True
    path = env.get("PATH")
    found = {tool: shutil.which(tool, path=path) for tool in ("node", "npm")}
    missing = [tool for tool, where in found.items() if where is None]
    if missing or not (root / "node_modules").is_dir():
        why = (f"no {' or '.join(missing)} on PATH" if missing
               else "no node_modules at the root (run `npm ci`)")
        touched = changed is not None and any(stamp.is_input(rel) or stamp.is_output(rel)
                                              for rel in changed)
        said = ("; the change touched web inputs or built files, so the check fails"
                if touched else "")
        print(f"moxi-dev check: the built web files were not compared with their "
              f"sources: {why}{said}", file=sys.stderr, flush=True)
        result.web = "fail" if touched else "skipped"
        return not touched
    # The path `which` found: on Windows npm is `npm.cmd`, which a bare `npm` can't start.
    ok = run([found["npm"], "run", "check"], root, env) == 0
    if ok and (full or (changed is not None and any(stamp.is_input(rel) for rel in changed))):
        ok = run([found["npm"], *NODE_TESTS], root, env) == 0
    result.web = "pass" if ok else "fail"
    return ok


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="moxi-dev check",
        description="Run the checks a change must pass before it merges: the lock, the "
                    "tag, comment-reference, naming and Ruff checks, "
                    "the release, pronoun, machine-text, shown-time and read steps, "
                    "then the import rules and the tests "
                    "of every package the change touches (or of the packages "
                    "--package or --leave-out select), in an environment of the "
                    "check's own. In the touched pick, a page's build stamp picks "
                    "nothing and tools/web/client.d.ts picks ui and moxi-dev; with "
                    "--with-dependents, each keeps its wider pick. Run it from the "
                    "repository's root.")
    parser.add_argument("--full", action="store_true",
                        help="check every package, whatever changed, and run every "
                             "test tier but live")
    parser.add_argument("--base", metavar="REV",
                        help="count the changes since HEAD left REV, and compare the "
                             "durations with REV's records (default: main)")
    parser.add_argument("--target", metavar="REV",
                        help="the branch the change lands on, whose released CHANGELOG "
                             "versions take no new line; for a --base that names the "
                             "commit HEAD left it at (default: --base's own tip, which "
                             "is also used when REV can't be read here)")
    parser.add_argument("--with-dependents", action="store_true",
                        help="check every package that depends on a touched one as well "
                             "(through a dependency group, only the package that "
                             "declares it), and every package when the lock or another "
                             "root file changes, as CI does")
    parser.add_argument("--finding", metavar="L<n>", action="append", default=[],
                        help="run only the tests marked with this finding; may be given "
                             "more than once")
    parser.add_argument("--package", metavar="NAME", action="append", default=[],
                        help="check exactly this package, by its folder under packages/ "
                             "or its distribution name, and no dependent of it; give it "
                             "once for each package; with --with-dependents, keep it "
                             "from that pick and run only its package steps")
    parser.add_argument("--leave-out", metavar="NAME", action="append", default=[],
                        help="check every package the check would otherwise take but "
                             "this one; give it once for each package")
    parser.add_argument("--test-file", metavar="FILE", action="append", default=[],
                        help="with exactly one --package, run only this test file of its "
                             "suite, by its name in the package's tests folder; give it "
                             "once for each file")
    parser.add_argument("--leave-out-test-file", metavar="FILE", action="append",
                        default=[],
                        help="with exactly one --package, run every test file of its "
                             "suite but this one, by its name in the package's tests "
                             "folder; give it once for each file")
    parser.add_argument("--part", metavar="K/2",
                        help="run part K of 2 of every suite and session of dependent "
                             "files, by the test kit's MOXI_TEST_PART, with no line-pass "
                             "reuse and no durations record; needs --receipt")
    parser.add_argument("--receipt", metavar="PATH",
                        help="with --part, write what the part ran to PATH as JSON: the "
                             "sessions of the plan, each one's collection before the cut "
                             "and what it ran")
    parser.add_argument("--static", action="store_true",
                        help="run only the tag, comment-reference, naming, Ruff, "
                             "release, pronoun, machine-text, shown-time, starts and read "
                             "steps, over the whole repository")
    parser.add_argument("--pick", action="store_true",
                        help="print the packages the change picks, as one JSON line, and "
                             "run nothing")
    parser.add_argument("--ignore", metavar="PATH", action="append", default=[],
                        help="with --pick, leave this changed path out of the pick, as "
                             "git names it from the root; may be given more than once")
    parser.add_argument("--only", choices=("refs", "names", "ruff", "pronouns",
                                           "machine", "times", "starts", "lint"),
                        help="run only this whole-tree code check, or with lint only the "
                             "packages' import rules (import-linter and deptry), after "
                             "syncing the check's environment")
    parser.add_argument("paths", nargs="*", metavar="PATH",
                        help="with --only, print findings only under these paths; with "
                             "--only lint, lint only the packages these paths are in "
                             "(default: every package)")
    return parser


def print_pick(root: Path, base: str, *, with_dependents: bool = False,
               ignore: Sequence[str] = ()) -> int:
    """Print the packages the changes since HEAD left `base` pick, as `--pick` does:
    the touched ones, or with `with_dependents` the check's wider pick. A changed path
    equal to one in `ignore` is left out before picking, and with `ignore` given the line
    names the paths it left out as `ignored`."""
    try:
        members = load_workspace(root)
        changed = changed_paths(root, base)
    except CheckError as exc:
        print(f"moxi-dev check: {exc}", file=sys.stderr, flush=True)
        return 2
    left_out = set(ignore)
    paths = [path for path in changed if path not in left_out]
    chosen = pick(members, paths, with_dependents=with_dependents)
    added = () if with_dependents else page_readers.every(root, members, chosen, paths,
                                                          base=base)
    for file in added:
        why = ", ".join(f"{reason.package} via {reason.via}" for reason in file.reads)
        print(f"moxi-dev check: pick: {file.package}/{file.file} reads {why}",
              file=sys.stderr, flush=True)
    if not with_dependents:
        found, why = page_readers.behind(root, members, chosen, paths, base=base)
        if why is not None:
            print(f"moxi-dev check: the reader tests {base} holds were not compared: {why}",
                  file=sys.stderr, flush=True)
        for one in found:
            print(one.said(base), file=sys.stderr, flush=True)
    shown = {"packages": [package.dir for package in chosen],
             "readers": [asdict(file) for file in added]}
    if ignore:
        shown["ignored"] = [path for path in changed if path in left_out]
    print(json.dumps(shown), flush=True)
    return 0


def _shown(path: str, selected: Sequence[str]) -> bool:
    if not selected:
        return True
    clean = path.removeprefix("./")
    wanted = [PurePath(one).as_posix().removeprefix("./").rstrip("/") for one in selected]
    return any(clean == one or clean.startswith(one + "/") for one in wanted)


def only(root: Path, step: str, paths: Sequence[str] = ()) -> int:
    """Run one whole-tree code check and print its selected findings."""
    scanner = {"refs": refs.scan, "names": naming.scan, "ruff": ruff_check.scan,
               "pronouns": pronouns.scan,
               "machine": machine_text.scan, "times": times.scan,
               "starts": starts.scan}[step]
    try:
        hits = scanner(root)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"moxi-dev check: {step} could not read the tree ({exc})", file=sys.stderr)
        return 2
    except machine_text.SecretsMissing as exc:
        print(f"moxi-dev check: {exc}", file=sys.stderr)
        return 2
    except machine_text.SetUnavailable as exc:
        print(f"moxi-dev check: {machine_text.unreadable(exc)}", file=sys.stderr)
        return 2
    shown = [hit for hit in hits if _shown(hit.path, paths)]
    for hit in shown:
        print(hit, flush=True)
    return 1 if shown else 0


def _lint_pick(root: Path, packages: Sequence[Package],
               paths: Sequence[str]) -> list[Package]:
    """The packages `--only lint` lints: those the paths are in, a path read from the
    root as the other `--only` checks read it; every package when no path is given."""
    if not paths:
        return list(packages)
    dirs = {package.dir: package.path.relative_to(root).as_posix() for package in packages}
    found = set()
    for path in paths:
        given = Path(path)
        if given.is_absolute():
            try:
                given = given.resolve().relative_to(root.resolve())
            except ValueError:
                raise CheckError(f"{path} is outside the repository") from None
        clean = given.as_posix().removeprefix("./").rstrip("/")
        hit = [name for name, rel in dirs.items()
               if clean == rel or clean.startswith(rel + "/")]
        if not hit:
            raise CheckError(f"{path} is in no package, so there is nothing to lint")
        found.update(hit)
    return [package for package in packages if package.dir in found]


def lint_only(root: Path, paths: Sequence[str] = (), *,
              env: Mapping[str, str] | None = None, run: Run | None = None,
              plan: Plan | None = None) -> int:
    """`--only lint`: sync the check's environment as the check does (`_Steps.sync`), then
    run the import rules of the packages `paths` are in, or of every package, through the
    check's own lint step (`_Steps.lint`), each package's findings printed as its tools
    give them. Ends with one line naming the packages, the sync, the lint and the exit
    code: 0 when every package passed, 1 when the sync or a package's lint failed, 2 when
    the workspace can't be read or a path is in no package."""
    env = os.environ if env is None else env
    result = Result()
    try:
        packages = load_workspace(root)
        chosen = _lint_pick(root, packages, paths)
        result.packages = [package.dir for package in chosen]
        steps = _Steps(root, packages, (), env, run or _run, plan or lint.plan, result)
        synced = steps.sync()
        ok = synced is not None
        if synced is not None:
            venv, suite_env = synced
            result.lint = []
            for package in chosen:
                ok = steps.lint(package, venv, suite_env) and ok
        result.code = 0 if ok else 1
    except CheckError as exc:
        print(f"moxi-dev check: {exc}", file=sys.stderr, flush=True)
        result.code = 2
    names = "unknown" if result.packages is None else ", ".join(result.packages) or "none"
    print(f"moxi-dev check: packages: {names} | sync {result.sync} | "
          f"lint {result.lint_text()} | exit {result.code}", flush=True)
    return result.code


def main(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    if args.paths and not args.only:
        _parser().error("PATH may be given only with --only")
    if args.package and args.leave_out:
        _parser().error("--package cannot be combined with --leave-out")
    selecting = "--package" if args.package else "--leave-out" if args.leave_out else None
    if selecting and (args.static or args.only or args.pick):
        _parser().error(f"{selecting} cannot be combined with --static, --only or --pick")
    if args.test_file and args.leave_out_test_file:
        _parser().error("--test-file cannot be combined with --leave-out-test-file")
    splitting = ("--test-file" if args.test_file
                 else "--leave-out-test-file" if args.leave_out_test_file else None)
    if splitting and len(args.package) != 1:
        _parser().error(f"{splitting} needs exactly one --package: it splits that "
                        "package's suite by file")
    if args.only and (args.full or args.base or args.finding):
        _parser().error("--only cannot be combined with --full, --base or --finding")
    if args.static and (args.only or args.full or args.base or args.finding):
        _parser().error("--static cannot be combined with --only, --full, --base or "
                        "--finding")
    if args.pick and (args.only or args.full or args.finding or args.static):
        _parser().error("--pick cannot be combined with --only, --full, --finding or "
                        "--static")
    if args.with_dependents and (args.only or args.full or args.static):
        _parser().error("--with-dependents cannot be combined with --only, --full or "
                        "--static")
    if args.target and (args.only or args.full or args.static or args.pick):
        _parser().error("--target cannot be combined with --only, --full, --static or "
                        "--pick")
    if args.package and (args.static or args.only or args.pick):
        _parser().error("--package cannot be combined with --static, --only or --pick")
    if args.ignore and not args.pick:
        _parser().error("--ignore goes only with --pick")
    if args.part is not None and args.receipt is None:
        _parser().error("--part needs --receipt: a part's run is read by its receipt")
    if args.receipt is not None and args.part is None:
        _parser().error("--receipt goes only with --part")
    if args.part is not None and (args.static or args.only or args.pick):
        _parser().error("--part cannot be combined with --static, --only or --pick: "
                        "they run no tests")
    if args.part is not None:
        try:
            part_of(args.part)
        except CheckError as exc:
            _parser().error(str(exc))
    if args.static or args.only:
        try:
            capped = _static_outer(argv)
        except (config.ConfigError, proc.CapError, scope.ScopeError) as exc:
            print(f"moxi-dev check: {exc}", file=sys.stderr, flush=True)
            return 2
        if capped is not None:
            return capped
    try:
        root = checkout_top(Path.cwd())
    except GitError as exc:
        why = f"not in a git checkout ({exc})" if exc.answer.state == git.NO_REPO else exc
        print(f"moxi-dev check: {why}", file=sys.stderr)
        result = Result(code=2)
        print(result.line(), flush=True)
        return result.code
    if args.only == "lint":
        return lint_only(root, args.paths)
    if args.only:
        return only(root, args.only, args.paths)
    if args.pick:
        return print_pick(root, args.base or "main",
                          with_dependents=args.with_dependents, ignore=args.ignore)
    if args.static:
        # The static steps start no test, so they run in place, with no scope.
        result = check(root, static=True)
        print(result.line(), flush=True)
        return result.code
    held = proc.capped_here()
    core_inner = scope.core_inner(os.environ)
    unit = (held.unit or core_inner) if core_inner and held is not None \
        and held.kind == "run" else scope.inner_unit(os.environ)
    if unit is None:
        # A marker that names no scope this process is in counts for nothing: the outer
        # and all it starts run without it.
        env = {key: value for key, value in os.environ.items() if key != SCOPE_ENV}
        return _outer(root, args, argv, env)
    return _inner(root, args, unit)


def _static_outer(argv: Sequence[str]) -> int | None:
    """Start a static or `--only` run in its configured run cap; None means in place."""
    policy = scope.read_policy(say=lambda text: print(f"moxi-dev check: {text}",
                                                      file=sys.stderr, flush=True))
    held = proc.capped_here()
    if held is not None and held.kind == "run":
        return None
    if policy.static_max_mib <= 0:
        if policy.required:
            raise scope.ScopeError("this machine requires a memory cap "
                                   "(memory_cap.required); set "
                                   "memory_cap.static_max_mib above 0")
        return None
    cap = proc.Cap(policy.static_max_mib, group=scope.run_group(held), kind="run",
                   name="static")
    child = proc.spawn([sys.executable, "-P", "-m", "moxi_dev", "check", *argv],
                       lifeline="watch", env=os.environ, cwd=Path.cwd(), cap=cap)
    if isinstance(child, int):
        raise RuntimeError("a non-detached capped start returned no child")
    code = child.wait()
    return 128 - code if code < 0 else code


def _part_args(args: argparse.Namespace) -> dict:
    """The check's `part` and `receipt` from `--part` and `--receipt`, the receipt's path
    made absolute from the folder the check was started in."""
    if args.part is None:
        return {}
    return {"part": part_of(args.part), "receipt": Path(args.receipt).absolute()}


def _say(text: str) -> None:
    print(text, flush=True)


def _commit_or_unknown(root: Path) -> str:
    try:
        return _commit(root)
    except CheckError:
        return "unknown"


def _outer(root: Path, args: argparse.Namespace, argv: list[str],
           env: Mapping[str, str]) -> int:
    """Run the check in a memory scope of its own (`moxi_dev.scope`), or in place where
    there is none, with `env` as its environment, and return its exit code."""
    started = time.monotonic()
    try:
        found = scope.figures(env, int(worker_args(env)[1]))
        policy = scope.read_policy(env, say=lambda text: _say(f"moxi-dev check: {text}"))
        if found is None and policy.required:
            raise scope.ScopeError("this machine requires a memory cap "
                                   f"(memory_cap.required); {scope.MEMORY_MAX_ENV}=none "
                                   "is not allowed")
    except (CheckError, config.ConfigError, scope.ScopeError) as exc:
        print(f"moxi-dev check: {exc}", file=sys.stderr, flush=True)
        result = Result(commit=_commit_or_unknown(root), code=2)
        print(result.line(), flush=True)
        return result.code
    system = scope.System(env=env)
    plan, host = scope.choose(found, system, policy, name="check")
    why = scope.skip_reason(found, host)
    if why is not None:
        picked = args.package if args.with_dependents else []
        named = [] if args.with_dependents else args.package
        result = check(root, full=args.full, base=args.base, target=args.target,
                       finding=args.finding, with_dependents=args.with_dependents,
                       named=named, left_out=args.leave_out, test_files=args.test_file,
                       left_out_files=args.leave_out_test_file, packages=picked, env=env,
                       **_part_args(args))
        result.memory = f"not capped ({why})"
        print(result.line(), flush=True)
        return result.code
    warning = scope.below_default(found)
    if warning:
        _say(f"moxi-dev check: {warning}")
    outer = scope.Outer(kind="check",
                        command=[sys.executable, "-P", "-m", "moxi_dev", "check", *argv],
                        found=found, host=host, system=system,
                        description=f"moxi-dev check in {root}", plan=plan, say=_say)
    try:
        outcome = outer.run(env)
    except proc.CapError as exc:
        print(f"moxi-dev check: {exc}", file=sys.stderr, flush=True)
        result = Result(commit=_commit_or_unknown(root), code=2)
        print(result.line(), flush=True)
        return result.code
    # The inner's summary, when it printed one, stays the last line: that sweep is quiet.
    swept = _sweep_after(outcome)
    if swept and (outcome.signum is not None or outcome.memory is not None):
        _say(f"moxi-dev check: {swept}")
    if outcome.signum is not None:
        scope.die_by(outcome.signum)
        return outcome.code
    if outcome.memory is not None:
        # The inner printed no summary: the outer's is the last line.
        result = Result(commit=_commit_or_unknown(root), code=outcome.code,
                        memory=outcome.memory, seconds=time.monotonic() - started)
        with contextlib.suppress(CheckError):
            _, result.temp_why, result.is_temproot_given = temp_env(env)
        print(result.line(), flush=True)
    return outcome.code


def _sweep_after(outcome: scope.Outcome) -> str | None:
    """Sweep what test runs left (`moxi_dev.temp.sweep`) once the scope's unit is gone,
    however the work in it ended; the sweep's line, None when it removed nothing or the
    unit was not seen gone (the next run's own sweep then takes what is left)."""
    if not outcome.is_gone:
        return None
    return _sweep().line()


def _inner(root: Path, args: argparse.Namespace, unit: str) -> int:
    """Run the check inside its scope: sample what it holds, end what it leaves running,
    and print the summary with the scope's memory field."""
    cgroup_dir = scope.own_cgroup()
    sampler = scope.Sampler(cgroup_dir).start()
    picked = args.package if args.with_dependents else []
    named = [] if args.with_dependents else args.package
    result = check(root, full=args.full, base=args.base, target=args.target,
                   finding=args.finding, with_dependents=args.with_dependents,
                   named=named, left_out=args.leave_out, test_files=args.test_file,
                   left_out_files=args.leave_out_test_file, packages=picked,
                   **_part_args(args))
    held = sampler.stop()
    if cgroup_dir is not None and unit.startswith("moxi-dev-check-"):
        count = scope.end_leftovers(cgroup_dir, keep=os.getpid())
        if count:
            _say(f"moxi-dev check: {scope.ended_line(count, 'check')}")
    report = scope.memory_report(cgroup_dir, held)
    for line in report.lines:
        _say(f"moxi-dev check: {line}")
    result.memory = report.field
    print(result.line(), flush=True)
    return result.code
