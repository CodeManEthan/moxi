# moxi-dev

The contributor tools for the Moxi repository. It is a development package: the
repository's `uv sync` installs it, and no Moxi module depends on it at run time.

- `moxi-dev check` runs the checks a change must pass before it merges: the lock, the
  tag, comment-reference, naming and Ruff checks, the release, pronoun, machine-text,
  shown-time, starts and read steps (see below), the
  contract's import rules (import-linter and deptry) and the tests of the packages the
  change touches, each package's run ending
  at a bound (see "The bound on each package's run" below). A root file touches the
  packages whose tests read it, and one no table lists touches every package. A
  package's `module.py` touches services as well, whose page and its tests draw what
  every installed module declares; under `--with-dependents` too. The
  default scoped check also runs test files in dependents that read the touched
  packages. `--with-dependents` picks as CI does: the touched packages, every
  package that depends on one (through a dependency group, only the package that
  declares it), and every package when the lock or another root file
  changes. Outside `--full`, the lock and the static steps run first, and a failed static
  step stops the check before the packages' steps; a failed import rule stops it before
  any test runs. A test in the `slow`, `browser` or `build` tier runs when a path its
  `touches` mark names changed; `--full` runs every package and every tier but `live`,
  and stops at no static or lint failure; `--finding L<n>` runs only the tests marked
  with that finding (see "The tag check" below); `--static` runs only the
  whole-tree static steps (see "The code checks" below); `--only lint` runs only the
  packages' import rules (see "The code checks" below); `--pick` prints the packages
  and added files and runs nothing (see below); `--package NAME` checks exactly the
  named packages and `--leave-out NAME` every package but them; with
  `--with-dependents`, `--package NAME` runs one package from that wider pick (see
  below). It runs no `timed` test, in any
  form: it holds each one back and its last line counts them as `timed held <n>`;
  `moxi-dev timed` runs them. A finding whose tests are all timed counts as found, with
  a line that says so. Its last line also gives the tests' seconds, the slowest 5 %'s
  share of them and the change against the newest record on `main` (one record per
  commit, kept under git's own directory; each write keeps the newest 50 records by
  their last write and removes the older ones, which only stand in for a newer one the
  comparison and the pre-check's shard plan would read first). On Linux it runs in a memory-capped scope of
  its own (see "The memory cap" below), and its last line says what memory it held.
- `moxi-dev cap [--] CMD [ARG...]` runs one command in the same kind of memory-capped
  scope.
- `moxi-dev precheck show`, `run` and `settings` expose a check as short, stateless
  parts. `show --parts -` judges only the JSON parts handed on standard input; `run`
  runs one owed part in the check's memory scope and prints its result; `settings`
  prints the exact workers, memory figures, lock, the Python the project asks for
  (not the one the check's environment holds, which lint makes partway through), tiers,
  sync and pytest settings that identify a compatible run. With a caller's list of line
  passes, `show` and `run` leave out what stands on them (see "Skipping what a line check
  already passed"). The command keeps no pass record. Its logs,
  run lock and detached-part result are under `.moxi-dev/run/precheck/` in the worktree.
- `moxi_dev.testing` is the test kit pytest loads automatically when moxi-dev is
  installed: the fence around each test, the run-level clear (see "A test run inside an
  agent's session" below), the tier markers, the durations each run writes, where a run
  keeps its temp files (see below) and the helpers tests share (`Seam` for a seam with
  two implementations among them). Each package still names the plugin in its root
  `conftest.py`, which is the path when plugin autoload is disabled. The arming fixture
  keeps its own environment patcher, so undoing a test's patches restores the fenced
  values, and waits for the writes a module finishes on a thread of its own, so none lands
  in another test's fence. Outside the function-scoped fence, the core refuses writes into real Moxi
  config and state while the pytest run is active.
- `moxi_dev.setting_keys` holds `check_setting_keys`, which a package that offers turns'
  guards calls in a test: it runs each guard on sample calls and fails one that reads a
  setting the package's `SETTING_KEYS` doesn't name.
- `moxi_dev.contract` holds the module contract check each package's
  `tests/test_contract.py` runs. `moxi-dev contract [--staged] [PATH]` runs it from a
  shell over any module's directory, inside the repository or not; `--staged` judges
  git's index, as the next commit lands, and in a git hook the index the hook was given.
  `START_LINE` is one line of up to 300 characters that tells an agent when to reach for
  the package, without the package's name in front. Use `row` when the package's `start`
  row in turns supplies the line.
  It also holds each failing or warning doctor row in `src/` to its words (`problem=`,
  and a fix the package writes itself given in parts), but in the files a package lists
  in `tests/rows-pending.txt`, one path per line, which only shrinks; and it holds a
  module's line in the core's catalogue to `requires` what the package's dependencies
  name.
- `moxi-dev new <module>` starts a new package under `packages/`.
- `moxi-dev stamp` checks that each web page's committed build matches its sources.
- `moxi-dev timed` runs the timed tests on their own, each counted only when little other
  work ran on the machine during it, and keeps their results per commit and machine;
  `moxi-dev timed show` reads them, and `moxi-dev timed schedule` runs them each morning
  on Linux (see "Timed tests" below).

`moxi-dev <verb> --help` shows a verb's own arguments. From the repository root:

```sh
uv sync
uv run moxi-dev check
```

## Pre-check parts

`moxi-dev precheck show [--base REV] [--target REV] [--parts -] [--passed LIST] [--json]`
divides the touched check into one part for each whole-tree static step, stamps and web comparison, lint, and one
or more test shards for each touched package. With no parts on standard input every
part is owed. A handed part counts only at the current commit under the current merge
base. A later object for the same part supersedes an earlier one.
`--target` names the branch the change lands on for the release step, as `moxi-dev
check`'s does; without it a `--base` that is a branch is the target as well. A part that
passed stands when the target moves on, so only the whole check, run last, sees a release
cut after it.

`moxi-dev precheck run [--base REV] [--target REV] [--parts -] [--passed LIST]
[--bound-s S] [--json] PART` runs
`next`, a part id such as `static:ruff` or `tests:rounds:2/4`, or `wait` for a detached
part. Test shards partition pytest node ids by a stable SHA-256 residue. A cut shard
that held two or more tests splits in two. A cut static, stamp or lint part, a cut shard
of one test, and a shard cut before its tests were counted run detached on their next
try, under the check's suite bound; a test that outlasts that bound fails there and is
never split again. A shard a split leaves with no test counts as covered. Only one part
runs in a worktree. A failed or cut part prints the last 40 log lines and the full log
path. `wait` prints the detached part's result once it has ended, and refuses it when
the tip or the tree moved while it ran.

When `MOXI_ROUNDS_PRECHECK_RUN` is set, `run` echoes its value in the JSON result and
keeps it through a detached run; otherwise `run` is null. The value is information from
the caller, not a pass credential. The caller decides whether to record the result.

The check itself clears every test-selection variable inherited from its caller and
runs each suite whole. Pre-check test parts set `MOXI_TEST_SHARD=k/n` themselves, beside
the same tiers, changed paths, browser plan, worker count, timed-test hold and suite
bound the check uses.

CI's Linux browser jobs run a package's browser tests in parts, one job each, with
`MOXI_TEST_PART=k/n`: every nth test of what the run's `-m` and `-k` select, in
collected order, from the kth on, for any n. The check clears it with the others.

## A check in two parts

`moxi-dev check [--base REV] --part K/2 --receipt PATH` runs one of the two halves of
a check, with K 1 or 2. Both parts run the same plan as the check without `--part`: the
same pick, the same dependent test files, and the lock, the whole-tree steps, the stamps
and the lint. Every suite and every session of dependent files gets
`MOXI_TEST_PART=K/2`, so it keeps every second test of what the rest of its selection
leaves, in pytest's own collected order, from the Kth on. The cut comes after the
timed-test hold: a held test is in neither part, and each part holds back the same
ones. Two parts run on the same
tip, base and dependencies hold each test of the check once. Nothing stands on a line
pass, and a part keeps no durations record and reads no delta: its times are half a
suite's. The summary line names the part after the packages.

`--part` needs `--receipt`, and `--receipt` needs `--part`. `--part` takes only `1/2`
and `2/2`, and neither goes with `--static`, `--only` or `--pick`. Every other form
stops the check with exit 2 and the reason, before anything runs.

The receipt is a JSON file with `format` 1, `tip`, `base` (the commit `--base`, else
`main`, names), `part`, `packages`, `steps` (the lock's, each whole-tree step's, the
stamps', the web's, the sync's and the lint's results), `complete` and `sessions`.
Before it reads anything else, a part removes what an earlier run left at PATH, so a
check that stops before the pick (a bad `--base`, a git or workspace error) leaves no
receipt at all; when that file can't be removed, the check stops with exit 2 before
anything runs. The check writes it once the packages are picked, again with every session of its plan
before the first one runs, again as each session ends and once more at its end. Each
write replaces the file whole, so a kill in the middle of one leaves the last write.
Each session names its `package`, its `role` (`suite`, or `readers` for dependent
files), its sorted `files` and its `selector`, and says whether its browser tests run
(`browser`: `run`, `left out` when Chromium can't start, or null). Once it ends it holds
what the test kit says of its collection: `collected` (its tests before the cut, the
held timed tests not among them),
`digest` (the SHA-256 of the UTF-8 JSON array of their ids in order, with no space
between items), `selected`, `ran` (each test whose run ended, counted once: a rerun
counts once and an ordinary skip counts), `omitted` (the tests of each tier left out),
`agree` (every xdist worker collected the same), `empty`, `exit` and `cut`. Two parts of
one collection give the same `collected` and `digest`; a collection that changed
between them gives another digest.

`complete` is true only when every session of the plan ran to its end (pytest's exit
0, 1 or 5), said what it collected with every worker agreeing, and ran every test it
selected. A run cut at its bound or interrupted, a check that stopped before its
sessions, and a session that said nothing of its collection read false. A failed test
reads in the session's `exit`, not in `complete`.

A session whose pytest ends with exit 5, no test, passes (`none` in the summary) only
when its collection proves an empty half (`empty`): one test or more collected, none
selected, and the stride of K/2 giving this part none; or, in a session whose every
test is timed, none collected and none selected while the hold held one test or more,
as the whole check runs none of them. Exit 5 without that proof is what it is in a
check without `--part`.

## Skipping what a line check already passed

A caller that records the checks it runs (Moxi's rounds module) can hand a check the
passing ones in `MOXI_ROUNDS_PASSED`: entries `<commit>:<merge-base>:<clean|hand>`,
newest first, joined by commas. `moxi-dev check` reads the list only from that variable
and has no flag for it; it ignores it under `--full`, `--finding`, `--package`,
`--part`, `--static`, `--only` and `--pick`, and no suite inherits it. `precheck show` and `run`
take the same list as `--passed LIST`, refused when the variable is set, and print it in
every command they name. Neither command writes a pass record.

A picked package stands on the first entry whose check picked it (read under that
entry's own merge-base) and that meets one of these:

- the entry is the tip itself under the tip's merge-base: the package is skipped whole;
- the entry is an earlier commit of the branch, the package's src makes no listing call
  (below), and since then nothing changed under the package, under a member of its set,
  or at a root file (any path outside every workspace member's folder);
- or the same, but across merges of the target the caller read as `clean`: the branch's
  own commits since change none of those, and the dependents pick of what the merges
  brought (`moxi-dev check --pick --with-dependents`'s rule) names neither the package
  nor a member of its set.

A package's set is read from the members' `pyproject.toml` files alone: its own
dependencies, every extra and its own dependency groups, moxi-dev, and each member that
registers an entry point into a group the package owns (a group `moxi.<x>` or
`moxi.<x>.<rest>` belongs to the member whose `moxi.modules` entry is `<x>`); from
those, dependencies and extras, transitively. A listing call is `moxi.modules.scan()`,
`installed()`, or `importlib.metadata.entry_points()` or `distributions()`, found with
`ast`; `moxi.modules.extensions(group)` is not one. A test file lists when it makes one,
when a `conftest.py` above it in the package does, or when a test module it or such a
conftest imports (or names in `pytest_plugins`) does.

A package standing on an earlier commit gets no lint, and its suite runs only its test
files that list, named on pytest's command line with the suite's own options, or nothing
when it has none; the pre-check owes that run as the part `tests:<package>:listing:k/n`.
One standing at the tip owes and runs nothing. The check prints a line for each package
that stands and adds `skipped <package>@<commit>` (or `skipped none`) after the
packages in its summary. An entry naming a commit git can't read is passed over. Nothing
stands on one git gave no answer about either, and a line says so with git's words. On a
worktree with changes nothing stands. The lock, the
static steps, the stamps and the sync run whatever stands.

## The code checks

The comment reference step reads Python comments and docstrings and TypeScript and MJS
comments under `packages/`. It checks names and source files cited in backticks and every
`--flag` in that text. A name passes when its parts occur in code or tracked data, or its
first part is a builtin or standard-library module. A source file passes when a tracked
path ends with it or a code string names its base name. A flag passes when code or
tracked data contains it. Built JavaScript is not read. Absolute, home-relative and glob
file references are left alone.

Put an outside reference in the root `.refs-allow` as
`<path> TAB <exact text> TAB <why>`. It applies to that text in that file only. The check
also refuses an exception line no current comment uses.

The naming step reads every live numeric key in each `settings.toml`, each argparse flag
and CLI verbs table in `src/`, and the parameters of every exported module API. MX1
refuses numeric durations or sizes without the house unit suffix. MX4 refuses the verbs
and switch-key words listed in `CONTRIBUTING.md`, an `enabled` key that is not a bool,
and one key leaf used with different types. Retired keys are skipped.

MX2 reads `MOXI_` variable-name literals in `src/`, except docstrings and module
announcements. A literal in code must use a module-level constant. That constant ends
in `_ENV`, is the variable's only constant, and belongs to the package named by the
variable's module prefix. `MOXI_TEST_` belongs to moxi-dev; variables with no module
prefix belong to the core. Tests and announcements may write the literal directly.

MX3 reads Python bindings under every package's `src/`, `tests/` and other tracked
paths. It holds environment mappings to `env`, caught exceptions to `exc`, directories
to `<what>_dir`, database connections to `conn` or `<what>_conn`, open files to `fh` or
`<what>_fh`, print callbacks to `say`, and actor parameters to `by`. It does not treat
`urlopen` or `popen` results as files, non-database `connect` calls as database
connections, or stored `actor` fields as parameters.

Ruff runs from the repository root as `ruff check --no-cache .`. The root
`pyproject.toml` selects N, A, FBT and F821, ignores N818, excludes the core's vendored
code, and declares MX as an external code so MX marks are valid. Ruff reports PEP 8
naming, builtin shadowing, boolean traps and undefined names in the same check summary as
the other steps. F821 catches a name a merge left without its import: fix it with the
import, and mark a line only where the name is defined in a way Ruff can't see.

A valid MX mark with a reason suppresses that naming rule on its line. The naming step
refuses a bare `# noqa` and an MX, N, A, FBT or F821 mark without ` -- <why>`; put a parameter
exception on its function definition line and a settings exception on the key's table
line.

The pronoun step reads what each package shows or ships: the string literals and
docstrings of its Python under `src/` (by token, so names and comments are not read), the
string literals, template text and comments of its web sources under `web/src/`, and its
`README.md`, `docs/*.md` and bundled `SKILL.md` files. It refuses he, his, him and himself <!-- noqa: MX5 -- names the words the step refuses -->
as whole words in any case; a word joined by a dot to the name before it is code and
passes. Tests, CHANGELOGs, built bundles and the core's vendored code are not read. Each
hit prints as `path:line: word` with the fix. A genuine use carries `noqa: MX5 -- <why>`
on the same line, in the file's comment syntax (`#`, `//` or `<!-- -->`); the step
refuses a mark with no reason and a mark on a line it would not refuse.

The machine-text step refuses text that holds on one machine only. It reads every file
git lists (tracked, or untracked and not ignored) that is UTF-8 text, every line of it,
comments included, but `.github/`, the core's vendored code, each package's built page
folder, `uv.lock` and `package-lock.json`, the allow and path lists
(`.residue-allow`, `.refs-allow`, `.secrets-allow`, `.public-paths`) and LICENSE files.
A file under a package is a test when a directory below the package is named `tests` or
`test`, or its name is `conftest.py`, starts with `test_` or holds `.test.`. It refuses:

- a path into one user's home folder (`/home/<user>`, `/var/home/<user>`,
  `/Users/<user>`, `<drive>:\Users\<user>`, and WSL's `/mnt/<drive>/Users/<user>`) in
  shipped text, the user starting with a letter or digit in any script. A placeholder,
  an example user (`you`, `me`, `user`, `username` or `name`, in any case, with or
  without digits) and a folder that is no one person's pass: Windows' `Public`,
  `Default` and `All Users` (in any case, as Windows reads them), macOS' `Shared` and
  `Guest`, and `linuxbrew`, the account Homebrew on Linux installs into, each as the
  whole segment (`Public.x` is a user's name). So does a path from the reader's own
  home (`~/...`). Tests pass this rule: a test's made-up home is data no machine
  resolves.
- a name from your own private-names list, the one secrets keeps in its config, in any
  file. No line the step prints names it: on a line that holds one, the home-folder
  line prints the root alone (`home folder /home/`), and a segment of a file's path
  that holds one prints as `<private name>`. An empty list finds nothing; a
  list secrets can't read stops the check with exit 2 (`moxi config secrets check`
  says why), and so does a moxi-dev installed without moxi-secrets, which reads the list.
- a package-manager command in any file: apt-get, apt, aptitude, dnf, yum, zypper,
  pacman, apk, brew, port, snap, flatpak, choco, winget or scoop, by its name or called
  from a folder (`/usr/bin/apt-get`), followed by a verb such as install, remove,
  update or dist-upgrade (options allowed, with their values, as in `-o K=V`), or
  pacman with its operation flag, or the same as an argv list. It counts anywhere on a
  line, in a sentence or a string as much as in a shell line. port, snap and apk are
  ordinary words too, so they count only where a command starts: at the start of a line
  (past a comment's opening, a shell prompt such as `$ ` or `PS C:\> `, a Dockerfile's
  `RUN `, and any `NAME=value` assignments), or after `sudo` and its options
  (`sudo -u root `), `&&`, `||`, `;`, `&`, `|` or a backtick that opens inline code, not
  one that closes it; as an argv list, when the quoted manager comes first. "each port
  update is logged" and "the `host` port update is logged" pass. A sentence that only
  names a manager passes, and service managers (systemctl, launchctl and the like) are
  not in the rule.

Each hit prints as `path:line: machine text: ...` with the fix. A genuine use, a line
written for one platform or naming a place every machine of a kind has, carries
`noqa: MX6 -- <why>` on the same line, in the file's comment syntax or in a docstring's
text; a JSON line takes none. The mark lets the line's home folder and command stand,
never a private name: text that is public on purpose goes in secrets'
`private_names.allowed`, which publishing's commit check reads too. The step refuses a
mark with no reason and a mark on a line with nothing for it to let stand.

The shown-time step reads shipped Python and TypeScript sources under `packages/`,
apart from tests, vendored code, declarations and the two shared formatter sources. It
refuses local-zone reads, platform date formatting, display directives, stamp cuts and
time-like values interpolated into text. A source line passes when it calls the shared
formatter, carries `noqa: MX7 -- <why>`, or has an identical
`<path>: <stripped source line>` row in its package's `times-pending.txt`.

Pending rows form a multiset, so duplicate source lines need duplicate rows. Editing or
removing a source line makes the old row stale, and a scoped check refuses growth from
the merge base. A full or static check validates the current rows without comparing a
base. Each problem names the path, line, shape and fix.

The starts step (`MX8`) reads every `.py` file under a package's `src/`, vendored code
left out, as a syntax tree: a helper Python starts with `-P` or `-I`, so it runs the
same from every folder. It refuses a list, a tuple or a call's arguments where `-m` or
`-c` follows a Python (`sys.executable`, or a name, a call or a text that reads as
`python`, `pythonw` or `py`) with neither option between them, lists and tuples added in
one expression counting as one; the same where
`-m` is followed by a module of Moxi's own or by `__name__`, with neither option before
it; and an import of `multiprocessing` or a use of `ProcessPoolExecutor`. `-m pytest`
passes, since a project's tests import its own code. A rightful exception carries
`# noqa: MX8 -- <why>` on the line of the `-m`, the `-c` or the import. The step can't
see a command line built over several statements, or one inside a string.

The read step keeps each package's declared lists complete. It reads every member's `.py`
files (git's tracked and untracked files, less the ignored ones) for a read that names
another member without a plain `import`: a dynamic import (`import_module`,
`importlib.resources.files`, `importorskip`, `__import__`, `find_spec`, `mock.patch`,
`monkeypatch.setattr` or `delattr` with a dotted name), a module-level `pytest_plugins`,
`moxi.modules`' `load`, `announced` or `available`, a string holding an `import` line of
a member (a script a test runs in a child), another member's folder pulled by a path
from `__file__` or through `packages/<folder>`, and a `touches` glob under
`packages/<folder>`. The name may be a constant, a module-level name bound to a string
or a tuple of them, a loop variable over such, or an f-string whose head names a
member's import package. A read of a member outside the package's set (what its
`pyproject.toml` declares, followed as the line's skip follows it) fails the step:

```
moxi-dev check: reads: slots reaches comms (tests/test_join.py:12, modules.load) and doesn't declare it; add "moxi-comms" to slots' [dependency-groups] dev, or remove the read
```

The fix is the declaration, or removing the read; the step adds nothing to any list. A
name it can't read (an argument computed at run time) is printed on one `unread` line a
package and fails nothing. A plain `import` is the lint's: deptry already fails an
undeclared one. The step takes about 20 s on this repository.

`moxi-dev check --static` runs the tag, comment-reference, naming, Ruff, release,
pronoun, machine-text, shown-time, starts and read steps alone, over the whole repository,
with the lines, summary line and exit codes they give in a full check, and nothing else:
no lock check, no package picking, no stamps, web compare, sync, lint or tests, and
nothing that needs the network, so it suits a gate run before a push. On a large
repository it takes minutes, more on a slow or busy machine; its summary line gives the
total.

In the default scoped check, a dependent's test file is added when it imports a
touched package, names its distribution, or has a `touches` glob that matches a
changed path. The check follows imported names into test helpers, along with the code
that runs when each helper loads. It ignores reads in `conftest.py`. After the touched
suites, the check prints why each file was added and runs the files in one session per
package. The summary shows those sessions under `readers:`. These sessions earn
no whole-package pass or commit duration record.

Two kinds of change reach another package's browser tests with no dependency between
the packages, and the scoped check adds those browser test files too, whatever the
packages depend on (`moxi_dev.page_readers`), and runs them with their browser tests:

- A module's declared words. A change to a package's `module.py`, or to a file it takes
  a value from (a module it imports, a file it names beside it), is read against the
  fork commit as the declarations it changes, each a name and the key whose value
  changed (`DAEMONS` `title`). Only text with a space in it counts as words: a name, a
  path, a command or a number is none. A package draws a declaration when one of its
  shipped source files reads the core's declarations (`moxi.modules` or `moxi.units`)
  and names the declaration and its key. Its browser test files that hold a text the
  change took out or put in are added; for words the check can't read, those that
  name the changed package.
- A changed page, component or form. A changed file of a package's page sources
  (`web/src`) is read as the `moxi-<package>-` tags and events it defines, before and
  after the change; a file that defines none (a model, a view) as those of the page
  files that import it. A change to its page server (`page.py`, `pagehandlers.py`) is
  read as the routes under `/m/<package>` its changed lines name, or the whole route
  when they name none. Every other package's browser test file that names one, itself
  or through a test helper it imports, is added. Built files are not read: a bundle
  holds every name of the page.

A browser test file that reads the change can have come to `main` after the branch
left it. Before the first suite the check names each one `main`'s tip (the tip of
`--base`, or `--target`) holds while the tree lacks it, or holds as the fork commit had
it while `main` holds it changed, read from that commit, and fails there, running no
tests: `moxi-dev check: main holds <package>/<file>, which reads ..., and this tree
lacks it; merge main, then check again`, with `behind:` on the summary line. After the
suites it reads the tip again, for one that moved while they ran, and names and fails
the same way. No test runs out of another tree. Where
the tip can't be read here (a cloud checkout without it), a line says so and nothing
fails for it.

The merge queue's wider check covers the core's dependents, tests of the core and
moxi-dev, the rest of other packages' browser tests, and reads the test source does
not show. A change to moxi-dev itself adds no reader files.

`moxi-dev check --pick [--with-dependents] [--base REV] [--ignore PATH]` reads the
workspace and the changed paths as the check does. It prints one JSON line and runs
no check steps. `packages` lists the picked folders under `packages/` in workspace order.
`readers` lists added files with their `package` and package-relative `file`. Each
`reads` entry names the touched `package` and how the file reads it under `via`
(`import`, `distribution`, `touches`, `words <NAME> <key>` or `page <name>`). Each added
file is said on stderr as well, a line each: `moxi-dev check: pick: <package>/<file>
reads <package> via <via>, ...`, and so is each browser test file `main` holds that the
tree lacks, as the check says it, with no change to the exit code. With
`--with-dependents`, `packages` includes the dependents and `readers` is empty. It exits 0, or 2 with the reason on stderr and
nothing on stdout when the workspace or the base can't be read. The repository's
`queue.yml` workflow reads it, with `--with-dependents`, to check a merge queue's
candidate: its browser jobs run only for the picked packages. Its `check.yml` reads it
without, to check a branch's tip pushed to a `ci/` branch: a job runs for each package
the tip touches.

`--ignore PATH`, which may be given more than once, goes with `--pick` alone and is a
usage error with any other mode. Each changed path equal to a PATH, as git names it from
the root (no glob, no folder prefix), is dropped before the touch and dependents rules
run, so a bookkeeping file such as `uv.lock` or `.residue-allow` stops picking every
package. The JSON then gains `"ignored"`, the changed paths it dropped, sorted (`[]` when
no PATH was among them).

`moxi-dev check --package NAME` checks exactly the packages named, and `--leave-out
NAME` every package the check would otherwise take but them; each is given once for
each package, by its folder under `packages/` or its distribution name, as `moxi-dev
timed --package` takes it. `--package` adds no dependent and replaces the pick (or,
with `--full`, every package); `--leave-out` takes the named out of the pick, or out of
every package with `--full`. The changed paths still choose the `touches` tests, and
`--full` still runs every tier but `live`. The lock and the whole-tree static steps run
whatever the selection, and the summary's `packages:` names the packages checked. A
name that names no workspace package stops the check with exit 2 before any step. The
two refuse each other, `--static`, `--only` and `--pick`.

With exactly one `--package`, `--test-file FILE` runs only that test file of its suite
and `--leave-out-test-file FILE` every file but that one, each given once for each
file, by its name in the package's `tests` folder (`test_finish.py`). The two refuse
each other, and a FILE that names no test file there stops the check with exit 2 before
any step. Two runs that give one list to each run the whole suite between them, and a
test file added later runs in the leave-out one. A run of part of a suite keeps no
durations record.

The repository's `ci.yml` splits both Windows and macOS this way, so each job finishes
inside its limit. Its shared `other` matrix checks fixed package groups with `--package`.
`rounds-windows` and `rounds-macos` check rounds in legs: every leg before `rest` names
its `--test-file`s, and `rest` gives their union as `--leave-out-test-file`s.

The merge queue uses the narrower `--with-dependents --package NAME` form. It first
picks as `--with-dependents` does and keeps only the named packages, by their folders
under `packages/` as `--pick` prints them. It runs only the package steps: the
environment sync, the named packages' import rules, their tests and the durations. The
lock, static steps, build stamps and web compare run in the queue's separate static job.
A name the wider pick does not hold stops the check with exit 2. This form goes with
`--base` and `--finding`; it is a usage error with `--full`, `--static`, `--only` or
`--pick`.

Run one step without the lock, release, package, lint or test steps with
`moxi-dev check --only refs [PATH...]`, `moxi-dev check --only names [PATH...]`,
`moxi-dev check --only ruff [PATH...]`, `moxi-dev check --only pronouns [PATH...]`, `moxi-dev check --only machine [PATH...]`
or `moxi-dev check --only times [PATH...]`.
Each step still reads the whole tree, but paths limit the findings it prints.

`moxi-dev check --only lint [PATH...]` runs the import rules (import-linter and deptry)
alone, as the check's lint step runs them: it syncs the check's environment as the
check does, then lints the packages the paths are in, or every package when none is
given, printing each tool's findings. Its last line names the packages, the sync and the
lint; it exits 1 when the sync or a package's lint failed, and 2 when a path is in no
package. Run it before you hand a change in, beside `moxi-dev check --static` and
`moxi-dev stamp`: a full check reaches the lint only after the static steps, the stamps
and the sync.

## The tag check

Code, tests and docs in this repository give their reasons in plain words. The tag
check, which `moxi-dev check` runs over every text file git doesn't ignore, refuses short
reference ids that point into notes a reader of the repository can't see: a capital
letter and a number in square brackets, a section sign with a number, a severity word
with a number, and a few more. Those are the shapes of moxi-publishing's `ruling-tag` and
`round-pointer` rules, read from `moxi_publishing.rules`, so this check and publishing's
scan of a public repo refuse the same text; to them it adds two shapes only this
repository's own records use, a D-number and a finding id (below). Its line names the
file, the line and the text it refused. Write the reason the id stood for instead.

Some text has to look like an id because it is data, such as the input a test feeds the
pattern that refuses it. `.residue-allow` at the repository's root lets such text stand
in one file. Each line is `<path> TAB <exact text> TAB <why>`, the why saying what data
the text is. A line lets that exact text through in that one file and nowhere else.

A finding is one reported issue: a bug, say, given a name of the form `L<n>`, an L and a
number. A test that covers it carries the mark `@pytest.mark.finding("L<n>")` with that
name, and `moxi-dev check --finding L<n>` runs only the tests carrying it in the
packages the check picks (the touched packages, those and their dependents with
`--with-dependents`, every package with `--full`), so a fix can be checked against just
the tests written for it. When no picked package holds such a test, its line says so and
names `--with-dependents`, since a test in a dependent package may carry it. A
finding's name is let through inside the mark's arguments and refused everywhere else,
like any other id.

## The keep-sorted check

A list that changes add to, and whose order carries no meaning, can be marked so that two
changes adding to it meet only when their entries sort into the same gap: one entry per
line, in sorted order, between a `keep-sorted start` and a `keep-sorted end` comment.
CONTRIBUTING.md, "Lists that changes add to", gives the rules. `moxi_dev.keep_sorted`
holds them:

- `scan(package_dir)` reads every marked block in the package's `.py` and `.ts` files,
  and refuses one out of order, a duplicate, two items in one entry, a missing trailing
  comma where the other entries have one, a blank or less-indented line, and a block
  left open, ended without a start or started inside another. It also refuses a heading
  in the package's `README.md` that starts with a number, outside code fences, which it
  reads with `prose.prose_lines`, as the release step reads links.
- `unguarded(repo_root)` names each package under `packages/` that holds a marked block
  and no `tests/test_keep_sorted.py`.
- `check(package_dir)` is both. In a copy of the files that is in no git repository it
  raises `unittest.SkipTest`, which pytest reports as a skip; where there is a repository
  and git fails, it fails.

A package opts in with its own `tests/test_keep_sorted.py`, of the same shape as its
contract test:

```python
from moxi_dev import keep_sorted

def test_marked_lists_stay_sorted():
    assert [str(hit) for hit in keep_sorted.check(ROOT)] == []
```

It is not a step of `moxi-dev check`: it runs with the package's own tests. Files are the
ones git lists, read as UTF-8 with universal newlines, and each hit names its file from
the repository's root with `/`.

## The release step

Every package here is published to PyPI from this tree, so `moxi-dev check` checks what
publishing needs on every package, whatever the change touched:

- the core's catalogue (`packages/moxi/src/moxi/catalogue.toml`, the modules
  `moxi install` knows by name) lists exactly the packages that declare a `moxi.modules`
  entry point, each under its distribution name;
- every requirement one package places on another, in its dependencies or any extra,
  admits the other's version as it stands in the tree;
- each package declares `readme`, `license`, `requires-python`, `keywords`,
  `classifiers` and `[project.urls]`. A package that does not support Linux, macOS and
  Windows keeps only its supported operating-system classifiers and declares
  `[tool.moxi-dev.operating-system-classifier-exception]` with a one-line `reason` and
  a `pointer` to the URL, round or issue that ends the exception. `unowned` records a
  pointer that still needs routing. The check prints every package with an exception.
  Each package also has a `CHANGELOG.md` which its source distribution's
  `only-include`, when it sets one, lists, and its README links to nothing by a
  relative path (PyPI shows the README, where such a link leads nowhere; a link to a
  heading of the same page is fine);
- the `CHANGELOG.md` has one `## Unreleased` heading, above every version heading,
  where a build writes its lines; the first version heading after it is dated
  (`## 0.1.4 (2026-11-08)`), and the headings below that are history. The package's
  version is the newest dated version, or an undated one above it, which the next
  release takes. No `## Unreleased`, a second one, one below a version heading, a version
  heading between it and the newest dated one, and a version below the newest dated one
  each fail, with the fix;
- where the check reads changed paths (a scoped check, `--base REV` or the default
  `main`), a change may not alter a package's version or raise its floor on another
  package, in its dependencies or any extra. The fork point (`git merge-base`) is
  compared with the work tree. The release sets both (`moxi publishing bump`), and its
  commit, which dates the version in the CHANGELOG, passes. A new requirement, a lowered
  floor, a changed ceiling and a new package are no raise;
- there too, each `CHANGELOG.md` is merged into the tip the change lands on (`--target
  REV`, or the tip of `--base`) as the landing will merge it: by git, from the fork point,
  with the file's own merge driver (`union` here), the work tree's uncommitted lines
  included. A line the change adds that would stand under a version the tip's CHANGELOG
  already dates fails, naming the line and the version: a release cut there since the fork
  would take it, and the union merge leaves no conflict to say so. The fix is to merge
  that tip in and move the line under its `## Unreleased`. Correcting or removing a line
  of a released version passes. A line counts as added when the change puts in a whole
  entry (a bullet, or a paragraph after a blank line or a heading) and takes no text out
  at that place; where it takes text out there, moves a line or goes on with an entry
  already there, the line passes, and so does a new entry written right beside a corrected
  one, which can't be told apart. A release commit dates a heading the tip hasn't, so it
  passes, as does a package new there; a merge with a conflict, a driver other than git's
  own `text` and `union`, and a base or fork that can't be read say nothing of where lines
  land. Give `--target` when `--base` names the commit the branch left its target at,
  which no later release shows in: `moxi-dev check --base <merge base> --target main`.
  Where that name can't be read (a shallow clone, a project with no such branch) or is an
  older copy than `--base`, the step says so and compares with `--base`;
- a README link to a file in the repository, `<Repository URL>/blob/<ref>/<path>`,
  names the package's own release tag at its current version as the ref
  (`moxi-comms-v0.3.0`), so the page the index shows for a version links to that
  version's files. The tag scheme and the CHANGELOG heading reader are
  moxi-publishing's, which moxi-dev requires.

Each problem's line names the package, the field and the fix. After `moxi-dev new`,
the catalogue line is the one thing left to add by hand.

## A CHANGELOG in a merge over a release

A build writes its lines under `## Unreleased`. When main releases before the build
lands, git's merge puts those lines under the version just released, and the release step
refuses them. `moxi-dev settle-changelogs --target REV --tip REV` puts them right: run it
in a checkout where the merge of the two commits is made and not committed
(`git merge --no-ff --no-commit`), `--target` the commit of the branch the build lands on
and `--tip` the build's own, whichever is checked out. In each package whose CHANGELOG
dates a version on the target that it didn't where the build began:

- the entries the build added go to the top of the target's `## Unreleased`, in the
  build's order;
- an entry the build reworded or took out is reworded or taken out where the target has
  it. An entry put exactly where another was taken out is that one reworded. Where the
  target has reworded the same entry, its wording stays there and the build's goes under
  `## Unreleased`. An entry the build only moved stays where the target has it; one moved
  under `## Unreleased` that the target no longer holds goes under `## Unreleased`, while
  one moved down into a version that the target no longer holds stays for git's merge and
  the release step;
- everything else stays as the target has it, so a line the release dropped doesn't come
  back; any other change the build made to the file is merged in as git merges it.

A CHANGELOG with no release in between is left as git merged it, and a line the build
itself wrote under a released version stays for the release step to refuse. It exits 0,
also where it changed nothing, and 2 when a revision can't be read here or the two commits
share no history.

In a merge queue run by Moxi's rounds, the project's settings name it, and every merge of
the queue and of `moxi rounds merge-target` runs it:

```toml
settled_files = { paths = ["packages/*/CHANGELOG.md"], commands = ["moxi-dev settle-changelogs --target {target} --tip {tip}"] }
```

The queue's check of a batch it lands on a main that moved is given `--target main`
beside `--base`, so that a line main already holds isn't counted as the batch's.

## The web build's stamp

A module with a web page commits the files `npm run build` makes beside its sources, with
`build-stamp.txt`, a hash of the build's inputs. `moxi-dev stamp` recomputes that hash in
Python, with no Node, and fails a page whose sources changed without a rebuild. A page's
`build-stamp.txt` picks no package in the touched pick; with `--with-dependents` it picks
that page's package, and `--full` picks every package. `moxi-dev check` checks every page's
stamp, whatever the pick, then, where Node and the root's
`node_modules` are present, `npm run check`, which compares the built files byte for byte
with a fresh build, so a hand-edited built file fails too. Where they are missing, the
check prints why the compare was left out and reads `web skipped`, unless it is a scoped
check whose changed paths hold a web input (a package's `web/` files, `tools/web/`, the
root's npm lock) or a built file (under a package's `src/moxi_<name>/web/`): then its
line says the change touched web inputs or built files, and it reads `web fail` and
fails, since it could not check that change. Under `--full`, and under `--package`, which
checks the named packages rather than the change, it reads `web skipped`. Once the compare
passes, a scoped check whose changed paths hold a web input, and a `--full` check, run
every web workspace's Node tests with `npm test --workspaces --if-present`, the line the
merge queue's web job runs, so a change to one page also runs the tests of every page that
reads its sources; a failing test reads `web fail` and stops the check before the sync. A
check whose changes hold no web input, and a `--package` check without `--full`, run no
Node tests. The pre-check's stamps part hands the step its changed paths, so it runs the
Node tests exactly when the check would. As a pre-commit hook it reads the index and
checks only the pages the commit touches, so a commit that touches no page is never
stopped by one. To install it, put this in `.git/hooks/pre-commit` and make it executable:

```sh
#!/bin/sh
exec uv run --locked moxi-dev stamp --staged
```

## Screenshots of the pages a change touches

`moxi-dev shots` takes the screenshots `moxi rounds render` hands to the render judge, and
writes their `index.json` (the rounds README, "The render index"). It reads the paths the
commits from `--since` to HEAD change and finds the pages. On HEAD's first-parent line,
a merge counts only paths that differ from every parent, so changes carried in from any
branch, including one other than the target, do not select pages on their own. To shoot
those pages, name them with `--pages`.

- a changed path under a package's `web/` or `src/<name>/web/`, or its `page.py` or
  `pagehandlers.py`, or a changed Python file under its `tests/` that holds a `render`
  mark, names the package; its tests marked `render` are run, and each
  shoots its page through ui's `ui_render`. A changed module none of whose render tests
  shot a page is shot on an empty shell, marked `data = "empty"`;
- a changed path under `packages/ui/web/` or `packages/ui/src/moxi_ui/web/` adds a sample
  of the other modules' render tests, in the band's order, up to `--max-pages` pages; the
  rest are listed under `left_out`;
- each page of `--pages` is shot by its package's render tests; one no module or test
  shoots is listed under `missing`. With `--at base`, a page the tip's set shot is shot
  by the test the tip's index names for it (its record's `test`), where the base holds
  that test; the tip's index is the `index.json` in the folder above `--out`, where
  `moxi rounds render` keeps the tip's set.

Each package's run is `pytest -m render --ui-shots DIR` in its own directory, in the
check's environment, so its conftest and the test kit's fence hold. Only pages of modules
the workspace declares are kept. `--widths` and
`--dark-widths` reach the fixture as `--ui-shot-widths` and `--ui-shot-dark-widths`.
`--round`, `--stage`, `--since` and `--at` are given back in the index, with HEAD as its
`head`. It exits 0 whenever it wrote the index, 1 when a package's run failed before any
shot, and 2 when it could not start.

A Moxi checkout's render command, in the operator's config:

```toml
[projects.moxi.render]
command = ["uv", "run", "--locked", "moxi-dev", "shots", "--root", "{root}",
           "--round", "{round}", "--stage", "{stage}", "--since", "{since}",
           "--at", "{shot_at}", "--out", "{shots}", "--widths", "{widths}",
           "--dark-widths", "{dark_widths}", "--pages", "{pages}",
           "--max-pages", "{max_pages}"]
paths = ["packages/*/web/**", "packages/*/src/*/web/**",
         "packages/*/src/*/page.py", "packages/*/src/*/pagehandlers.py"]
```

## A test run inside an agent's session

A test run started in an agent's session sees what a run in CI sees, in two parts.

**The run-level clear.** The fence empties each test's environment, but a fixture of
wider scope, collection and the processes they start see the run's own. So when a run
starts, before collection, any fixture or any xdist worker, the test kit removes from its
own environment what a harness or a Moxi module stamps into an agent's session: every
name starting `CLAUDE`, `CODEX_`, `OPENCODE`, `GROK_`, `MUSE_` or `PI_`, Claude Code's names
outside those prefixes, and every `MOXI_` name but the kit's own `MOXI_TEST_` names, the
start mark `MOXI_STARTED_BY`, the locators (`MOXI_HOME`, a `MOXI_<NAME>_HOME` or
`MOXI_<NAME>_RUNTIME_DIR`) and the run's inputs. If the environment has a non-empty
`GROK_AGENT`, `GROK_SESSION_ID`, `MUSE_SESSION_ID` or `MUSE_THREAD_ID`, the clear also
removes the generic names Grok and Muse set outside their prefixes. Without one of those
markers, it leaves the generic names alone. A run's input is a
name the command starting the run sets for a pytest plugin of the run: the plugin lists
it in a module-level tuple, `RUN_INPUT_ENV`, and the kit keeps every name a plugin loaded
by then lists. The contract check refuses a `MOXI_` read in a module's plugin file
(a `src/` file that defines a top-level `pytest_*` function) that its `RUN_INPUT_ENV`
doesn't name. On Windows names match without case. A variable a test or fixture sets
later is left alone.

The names outside the prefixes:

| harness | sets | clear rule |
|---|---|---|
| Claude Code | `AI_AGENT`; on its tool commands `GIT_EDITOR`, `COREPACK_ENABLE_AUTO_PIN`, `NoDefaultCurrentDirectoryInExePath` | every run (`AGENT_ENV_NAMES`) |
| Grok | on its shell commands `PAGER`, `GIT_PAGER`, `GH_PAGER`, `MANPAGER`, `SYSTEMD_PAGER`, `AWS_PAGER`, `GIT_EDITOR`, `NO_COLOR`, `FORCE_COLOR`, `CLICOLOR`, `CLICOLOR_FORCE`, `GIT_TERMINAL_PROMPT`, `GIT_SEQUENCE_EDITOR`, `CARGO_TERM_PROGRESS_WHEN`, `CARGO_TERM_PROGRESS_WIDTH`, `NPM_CONFIG_PROGRESS`, `PIP_PROGRESS_BAR` | `GIT_EDITOR` on every run; the rest when a Grok or Muse marker is non-empty (`MARKED_HARNESS_ENV`) |
| Muse | on its shell commands `TRACEPARENT`, `TRACESTATE` | when a Grok or Muse marker is non-empty (`MARKED_HARNESS_ENV`) |

Grok also sets `TERM`, `GPG_TTY`, `GRADLE_OPTS` and `MAVEN_OPTS` on its shell commands.
The clear leaves those four alone: the first two describe the terminal, and the build
options may hold your own settings and credentials.

**The run's name.** The core's agent test (`moxi.terminal.agent`) also walks up the
process tree for a harness. So right after the clear, the run's controlling process sets
`MOXI_TEST_RUN_PID` to its own pid (an xdist worker keeps its controller's), and the
fence passes it to each test. The agent test stops at the pytest run that variable names
and nowhere else: every process of the run that carries it, the children that inherit or
copy the environment included, answers as in CI, where no harness runs above the suite.
A child whose environment a test builds from nothing lacks it and answers as it would
outside a test; pass `MOXI_TEST_RUN_PID` on to it. A pytest run that doesn't load the
kit, and a process merely called `pytest`, answer as they would anywhere else.

## Where tests keep their temp files

`MOXI_TEST_TEMP` decides where a test run keeps pytest's temp root and the kit's short
directories (sockets, per-test homes). Set it once in your shell profile or your
harness's environment; nothing else needs setting.

| | Linux | macOS | Windows |
|---|---|---|---|
| `disk` (the default, and what unset means) | `/var/tmp` | pytest's own (`$TMPDIR`) | pytest's own (`%TEMP%`) |
| `ram` | `/dev/shm` | as `disk`, saying so | as `disk`, saying so |

Any other value stops the run before a test runs. A `ram` run on Linux goes to disk, and
says why, when `/dev/shm` isn't tmpfs, has too little free space, or the machine or the
run's memory limit can't spare what the run needs. In memory, a passed test's files go
when it ends and the whole run's, failed tests' and browser traces included, when the
run ends; keep `disk` to look at them afterwards. pytest's header says where the temp is
and why (`moxi-dev temp: ...`).

A check keeps its tests' temp on disk whatever is set, so `ram` serves only runs
outside a check (a plain `pytest`, a targeted run): `moxi-dev check` gives its suites
`MOXI_TEST_TEMP=disk` and names the reason in its summary's `temp` field, and
`moxi-dev timed`, whose results the checks are held to, does the same.

A `--basetemp` you pass is pytest's alone, once the kit has checked that pytest may
empty it: a shared temp root, a folder that holds one, pytest's `pytest-of-<user>`
container, and the folder of a run still in progress (a `pytest-<N>` whose `.lock`
names a process that runs) or a path inside it, stop the run before a test runs. A
run a test of that same run starts inside the run's folder is let through.
A `PYTEST_DEBUG_TEMPROOT` you set is used when
`MOXI_TEST_TEMP` is unset; a set `MOXI_TEST_TEMP` overrides it, and the header says so.

Each run sweeps, at its start, what earlier runs that were killed left behind: only
directories this kit made, beside its own owner record, once no process holds that
record's lock and the directory is over a minute old. It never touches anything else.

Set `MOXI_TEST_SWEEP_KILLED=on` to also remove numbered pytest basetemps left by killed
runs. The sweep removes one only when its `.lock` names a process that no longer runs and
nothing in the folder's first two levels has changed for an hour. It keeps pytest's
newest three, `pytest-current`'s target and every folder without a readable `.lock`.
Unset, this extra removal is off and pytest's own retention stands.

When a run uses moxi-ui's `ui_browser`, only that fixture's setup points Playwright's
driver and browser at the run's owned `mx-*` directory; the process environment and
`tempfile` cache are restored before another fixture or test runs. A `ram` run gives the
browser a second owned directory on disk. The directory goes when the run ends, or at
the next run's sweep after a killed run. Under `moxi remote run` without --system-temp,
`mx-*` directories never hold the browser temp: an existing temp path
inside a folder with a regular `moxi-work.marker` stays where it is, for that folder's
removal to take.

## Timed tests

A test marked `timed` asserts a wall-clock budget, which a busy machine breaks whatever
the test does, so `moxi-dev check` never runs one. `moxi-dev timed` does, from the
repository's root:

```sh
uv run --locked moxi-dev timed [--wait-s S] [--idle-line CPUS] [--package NAME]...
    [--finding L<n>]... [--machine NAME] [--record-dir DIR] [--no-record] [--scheduled]
```

It takes a run lock first (`.run-lock` in `<git common dir>/moxi-dev/timed/`; a second
run exits 2 and says another run is measuring), checks `uv.lock`, syncs its own
environment, `.moxi-dev/timed-env-3.12`, and runs each package's timed tests in one
session with no workers, every tier but `live`, writing under `.moxi-dev/timed-run/`. It
never touches the check's environment or files.

The idle gate (`moxi_dev.testing`, "The idle gate"): before each timed test the kit reads
how much other work ran on the machine, from the kernel's CPU counters less this run's
own CPU time, and again after it. A test counts only when other work over its own run
stayed under the line, 2.0 CPUs by default (`--idle-line`). The run waits for the line at
most `--wait-s` seconds in all (300 by default), spent once across every package. Each
test ends `passed`, `failed`, `skipped`, or `not measured` (the machine was busy during
it, whatever it read), which is neither a pass nor a failure. On macOS the gauge is the
one-minute load average; on Windows it is `systimes`, the busy rise of `GetSystemTimes`
less the CPU time of the session's own Job Object.

The last line is the summary:
`moxi-dev timed: commit <sha> on <machine> | passed <n>, failed <n>, skipped <n>, not
measured <n> (...) | total <s> s | exit <code>`. Exit 0: every test passed or skipped; 1:
one failed, or a session broke; 3: none failed and some were not measured; 2: it couldn't
start (the lock held, a stale `uv.lock`, a failed sync, a refused option, a git that gave no
answer or can't list the tree's changes).

`MOXI_TEST_TIMED_SLACK=<factor>` passes through to the tests and multiplies every budget
(`moxi_dev.testing`, "Timed tests"). The run records the factor with each result.

The record. Each run is kept at `<record dir>/<machine>/<sha>.json`, the record dir being
`<git common dir>/moxi-dev/timed` (never tracked, shared by every worktree of the clone),
or `--record-dir`. `--machine` names the machine (letters, digits and `._-`; the short host
name by default). A file holds each run (when, the machine's system, CPU and Python, the
gauge, the line, the wait, the factor, the exit, `scheduled` or `hand`), each test's newest
result per factor, and, from the newest complete run (no `--package`, no `--finding`, every
session collected), the list of timed tests it collected. Within a factor, a pass or
failure replaces any earlier result, a skip replaces only `not measured` or a skip, and
`not measured` replaces only `not measured`. A tree with changes of its own keeps no
record, and neither does `--no-record`. A tree with no git (a host's run tree) measures
the commit its `.moxi-dev/timed/commit.json` names and needs `--record-dir`.

What settles a test. Each machine has one set factor: the factor of its newest scheduled
run, 1 when it has none. A pass counts when taken at or under that factor, a failure at
or over it, and a skip at any factor; any other result is kept and marked, and doesn't
count. `--scheduled` exits 0 with `already measured` when the record of this commit
already settles every collected test at this run's factor.

`moxi-dev timed show [REV] [--days N] [--machine NAME] [--package NAME] [--json]` reads
the record along REV's first-parent line (`main`) back N days (7) from REV's time, each
machine on its own, the machine it runs on first. It prints each machine's set factor, its
newest measured commit and how many commits behind REV it is, its newest tick, and each
test's newest counted outcome with its reading and budget, a failure's range of commits,
and the tests with no counted outcome. A result with no reading shows its failure, skip
or xfail cause when the record has one. A line before the machines says how many tests
this machine's own strict reading covers; `--machine` naming another machine leaves it out.
Exit 1 when a test's newest counted outcome failed on any machine; 3 when some test of a
machine's set has no counted outcome, or no machine has a complete run in the window; 0
otherwise. A machine with no complete run and no counted failure is listed and stays out
of the exit.

`--package NAME` reads one package's tests, as a release reads its own. NAME is the
package's directory under `packages/` or its distribution name, as `moxi-dev timed
--package` takes it, resolved in the workspace of the tree `show` runs in; a name naming
no package there exits 2. Results are picked by the package each was filed under at its
run, so after a package is renamed or moved its old name is unknown and its new name has
nothing to read until a complete run at the new path. Every part of the reading counts
that package's tests alone: each machine's set, its outcomes, its newest measured commit
(its newest record holding one of the package's results, or `no result of <name> on the
walk`), the failures that make the exit 1 and the strict line. When the set the strict
line reads holds none of the package's tests, the line in its place is `<name> has no
timed test collected by a complete run on the walk to <commit>; nothing to read`. The exit
follows each machine's verdict as always: a machine whose cut set is empty has nothing
unsettled and reads 0. So the exit is 0 when no machine collected a test of the package, 1
when another machine's reading of it failed, and 3 when no machine has a complete run. A
test that landed after the newest complete run isn't in its set yet, so a release reads
that line beside the package's own `timed` marks.
`--json` carries `package`, the name given or null.

`moxi-dev timed take DIR --machine NAME` merges another machine's record, `DIR` being that
machine's directory inside its results folder, into this clone's record under `NAME`, per
commit: a file missing here is added, one both hold is merged (runs united by start time,
results by the rule above, the collected list from the later complete run), and nothing
here is removed. Its tick files are added when missing and never changed. A file that
doesn't parse, names another machine or has a format this moxi-dev doesn't know is named
and left, and the exit is 2; `nothing to take` (exit 0) when the source is missing or
empty, and exit 2 when its results folder is gone.

### The scheduled run

`moxi-dev timed schedule` runs the timed tests every morning: on Linux as systemd user
units, and on Windows as one Task Scheduler task per account. Run it once on each machine
that measures, from the tree it should measure (the source), which is a uv workspace root:

```sh
uv run --locked moxi-dev timed schedule --machine NAME [--slack F] [--idle-line CPUS]
    [--record-dir DIR] [--stamp] [--take NAME=DIR]...
```

On macOS it refuses (run `moxi-dev timed` by hand there). On a git clone the run tree is
a worktree of it, made with `git worktree add --detach` (a run tree removed by hand is
made again, its stale entry in the clone removed first), and the record goes to the
clone's git directory unless `--record-dir` says otherwise. On a tree with no git (a
synced copy, below) the run tree is a verified copy, `--record-dir` is required and
`--stamp` refused. The run directory, `<user cache>/moxi-dev/timed/<12 hex of the source's
path>` (`~/.cache` unless `XDG_CACHE_HOME` says otherwise; on Windows `<LocalAppData>`
in place of the user cache), holds the run tree (`tree/`), the machine's settings
(`schedule.json`) and the tick script (`tick.py`, with `tick_win.py` beside it on
Windows). `--slack` is the machine's set factor, 1 by default, which every scheduled run
passes as `MOXI_TEST_TIMED_SLACK`; `--idle-line` is passed to each run.

On Windows `schedule` registers the task `\moxi-dev-timed-<account SID>` through the
core's task call, at normal priority, firing at 08:00, 09:00, 10:00 and 11:00 local time
and stopped after 40 minutes; it runs `pythonw.exe -I <run dir>/tick.py`, so no window
opens, and the tick's lines go to `<run dir>/tick.log`. The task fires only while the
account is signed in; `schedule` says so when automatic sign-in is not set for it. With
`--stamp` the stamp is written at each tick only. The task is registered disabled unless
its row (below) reads on. On Windows the tick holds the run lock
for the whole tick and the run proves it with a token, since a Windows byte-range lock
belongs to the process that took it. When the interpreter the task names is gone, the
tick never runs: read the task's last result with `schtasks /query /tn <task> /v /fo
list`, then run `schedule` again. A one-tick test is `schtasks /run /tn <task>`, then the
tick's lines in `tick.log`.

It writes `moxidev-timed.timer`, which fires at 08:00, 09:00, 10:00 and 11:00 local time
and never runs a missed tick later, and `moxidev-timed.service`, which runs one tick (at
most 40 minutes) under the uv-managed Python 3.12 it found. When a uv upgrade has removed
that interpreter, the service prints `moxi-dev timed tick: <machine>: interpreter missing:
<python> (Python <version>); run schedule again` and exits 2. With `--stamp` it also
writes `moxidev-timed-stamp.timer`, every 5 minutes, and its service, which write the
stamp (below) when main has moved. Each unit starts with the mark `# moxi-dev timed: <run
dir>`. No name is in Moxi's own unit namespace (`moxi-*`), so `moxi services` can adopt
them.

The switch. Every service on a machine is a row of the `moxi services` registry, and the
timed run is two: `moxidev-timed`, and with `--stamp` `moxidev-timed-stamp` (on Windows
`moxidev-timed` alone, the task). `schedule` never arms, enables or starts a timer and
never turns a row on, so the run and its stamp are off until you turn them on:

- Before it writes anything, it reads each row with `moxi services show <row> --json`,
  `moxi` found on the PATH it was given. A row whose unit is another exits 2 with nothing
  written.
- On Linux, after the units are written and the user manager reloaded, each missing row
  is added, off: `moxi services add moxidev-timed --unit moxidev-timed.timer --timer
  --disable --at 08:00,09:00,10:00,11:00`, and `moxi services add moxidev-timed-stamp
  --unit moxidev-timed-stamp.timer --timer --disable --every 5m`. services wraps the
  timer: its runs pass only while the row reads on, and each run's exit is recorded,
  so a failed tick reaches services' alerts. A row that exists, on or off, is left as it
  is, and a timer already armed stays armed.
- On Windows the task is registered enabled only when its row reads on; with no row it
  is registered disabled and then added (`moxi services add moxidev-timed --unit <task>
  --timer --disable --at 08:00,09:00,10:00,11:00`).
- An add that fails prints its output and the lines to run again, and exits 2, with the
  units written and off.
- Turn the run on with `moxi services enable moxidev-timed` (and `moxi services enable
  moxidev-timed-stamp`), at the keyboard: services refuses it inside an agent's session.
- With no registry here (no `moxi` on PATH, or services not installed), the units are
  written and left unarmed, and the task registered disabled. `schedule` prints the add
  lines to run once services is there and the line that turns the run on by hand:
  `systemctl --user enable --now moxidev-timed.timer` (with the stamp timer), or
  `schtasks /change /tn <task> /enable`.

The old names. An earlier `schedule` wrote `moxi-dev-timed.timer`, `moxi-dev-timed.service`,
`moxi-dev-timed-stamp.path` and `moxi-dev-timed-stamp.service`. Once the new units and
rows are in place, `schedule` stops and disables the old timer and path unit and deletes
the old files that carry a moxi-dev mark, whichever source's run directory it names
(saying so when it is another's); a file of an old name with no moxi-dev mark is not
moxi-dev's and stays. A `schedule` that stops at or before its adds leaves the old units
as they were. The Windows task keeps its name.

Before the units are written, `schedule` checks, in order, and exits 2 with no unit left
when a check fails: each `--take NAME` is a machine of the machines record (below); the
source is a uv workspace root and its clone's top level; uv, Python 3.12 and, on a clone,
git resolve to absolute paths; with `--stamp`, the source is a clone, and each `--take`
folder exists; each row reads as above; linger is on, or it says the timer fires only while you are
logged in (`loginctl enable-linger` keeps it firing) and goes on; the run tree can be made
and `uv sync --locked --python <python>` in it succeeds, `<python>` being the Python 3.12
it found, so the run tree's `.venv` is never on uv's own default (a `.venv` built earlier
on another Python is rebuilt once on that one); each unit passes `systemd-analyze --user
verify`. `schedule` writes `schedule.json` last and every removal removes it first, so a
run directory without it is one a `schedule` didn't finish: the next `schedule` (or
`unschedule`) removes it, the clone's entry for its tree included, and makes it again.
A removal that leaves something names the first path that stayed and exits 2; run
`schedule` again once nothing holds it. When `schedule` stops at "not a valid Python
environment" in a run directory it had already made, run `unschedule`, then `schedule`.
Its last lines say whether each row reads on, or name `moxi services enable <row>`, and a
one-tick test: `systemctl --user start --no-block moxidev-timed.service`, which returns
at once, then, once `systemctl --user is-active moxidev-timed.service` no longer prints
`activating`, `journalctl --user -u moxidev-timed -n 5` for the tick's summary line.

`schedule` run again rewrites the settings, the tick script and the units (a new factor, a
take added) and never touches a unit's drop-in directory (`moxidev-timed.service.d/`), so
a drop-in of your own on the service, such as a note when a tick fails, stays. A drop-in
you made on the old service (`moxi-dev-timed.service.d/`) stays where it is: move it to
`moxidev-timed.service.d/` so it applies to the tick again. `moxi-dev timed unschedule`,
from the same source, confirms each unit carries this source's mark, removes its row
first (`moxi services remove <row>`; with no registry it says any rows stay), stops the
timers, removes the units, the old names under its mark included, and the run directory,
and leaves the record, the source and every drop-in. On Windows the core confirms the
task's source mark before it removes the row `moxidev-timed`, then the task. When the
run tree exists, both take the run lock first, and when a run holds it they exit 2 with
"a timed run is measuring here" and change nothing.

The tick. `tick.py` uses the standard library alone, so a commit that breaks moxi-dev
can't stop the next tick from bringing in its fix; what measures is the commit's own
`moxi-dev timed`. Each tick, in order; a step that fails prints `moxi-dev timed tick:
<machine>: <step> failed: <reason>` and the tick goes to step 6:

1. Lock: the run lock, taken without waiting, on a descriptor the run inherits.
2. Stamp (with `--stamp`): the stamp written when it is missing, doesn't parse or names a
   commit other than main's.
3. Tree: on a clone, `git checkout --quiet --force --detach main` in the run tree; on a
   tree with no git, the verified copy. A copy that doesn't verify ends the tick `not
   measured: tree not settled: <cause>`, which is no failure.
4. Run: `moxi-dev timed --scheduled --machine <name>` in the run tree, through `uv run
   --locked --python <python>` on the Python 3.12 `schedule` found, with the settings'
   `--record-dir` and `--idle-line`, the machine's factor, and the lock's descriptor in
   `MOXI_TEST_TIMED_LOCK_FD`. Its output, the summary line included, goes to the unit's
   journal. It is cut at 35 minutes.
5. Take: for each `--take NAME=DIR`, `moxi-dev timed take DIR/NAME --machine NAME`, on
   the same Python, whatever the run did.
6. The tick file, then the exit: 2 when the lock, the stamp, the checkout, the copy or a
   take failed, or the run exited 2 or couldn't start; 0 for a tree not settled or a run
   that exited 3, which the tick file records; 1 for a run cut at its bound; otherwise
   the run's own exit.

A change to the tick raises its `TICK_VERSION`, and then `schedule` must run again on each
machine to copy the new tick in. `show` prints each machine's newest tick's version beside
its own and marks an older one `run schedule again on <machine>`. `tick.py --hand [--slack
F]`, run with the run directory's Python, runs steps 1, 3 and 4 with a run that isn't
`--scheduled` and writes no tick file.

Tick files. Each scheduled tick writes `<record dir>/<machine>/ticks/YYYYMMDDTHHMMSSZ.json`,
named for its start in UTC, a JSON object with `format` (1), `machine`, `started`,
`tick_version`, `commit` (null when no tree was settled), `steps` (each of `lock`, `stamp`,
`tree`, `run` and `take`: `ok`, `failed` or `skipped`, and `tree` also `not settled`),
`failure` (the first failure line, or null), `not_settled` (the cause, or null), `summary`
(the run's summary line, or null), `run_exit` (the run's exit, or null), `not_measured`
(the summary's count, or null), `exit`, and `invocation` (systemd's `INVOCATION_ID`). A note
of your own may read them, from a drop-in on `moxidev-timed.service`; moxi-dev ships none.

### Measuring on another machine

A test host needs no clone and no git directory. A clone's working tree is synced to it
(by Syncthing, say) without `.git`, and its results are synced back:

- The stamp. `.moxi-dev-stamp.json` at the clone's root, which git ignores, names main's
  commit and lists every path of that commit's tree with its mode and blob hash.
  `schedule --stamp` on the clone writes it within 5 minutes of main moving (a timer
  every 5 minutes, which writes only when main names another commit) and at each of that
  machine's ticks, under its own lock,
  `.moxi-dev/stamp.lock`. The synced folder should leave out `.git`, `.venv`,
  `.moxi-dev` and the other paths git ignores, and carry the stamp.
- The verified copy. On the host, each tick reads every path the stamp lists from the
  synced tree and checks its bytes against the stamp before it writes anything; then it
  removes from the run tree what the stamp doesn't list (leaving `.venv`, `.moxi-dev`,
  `__pycache__`, `.pytest_cache`, `.ruff_cache` and `node_modules`), writes what differs,
  and records the stamp's commit for the run. While the sync hasn't landed, or the
  clone's working tree isn't main's, the tick ends `tree not settled: <cause>` (`missing
  <path>`, `differs <path>`, `stamp missing` or `stamp unreadable`), exit 0, and measures
  nothing; its tick file records `not_settled`.
- The results folder. The host keeps its record in a folder synced back to the clone's
  machine, its `--record-dir`. The folder should leave out the record's `.lock` and
  `*.part` files. On the clone's machine, `schedule --take NAME=DIR` names the folder the
  host's results arrive in, and each of its ticks runs `moxi-dev timed take DIR/NAME
  --machine NAME` after its own run, so the host's runs and tick files join this clone's
  record, which `show` reads. `moxi-dev timed take` does the same by hand.
- The host's name and the machines record. With machines installed (moxi-dev's
  `machines` extra) and a record that holds a machine, `schedule --take NAME` refuses a
  `NAME` the record lacks, so a host is named as the record names it; record it with
  `moxi machines add NAME --reach none --os <its system>`, since its results arrive by
  file sync and Moxi doesn't reach it over ssh (any `reach` passes). A record that can't
  be read refuses the same way. With machines absent or the record empty nothing is
  checked. moxi-dev reads no role, and `--machine` (the machine `schedule` runs on),
  `timed take`, `timed show` and the tick check no name.

For example, with the host's results folder `~/moxi-timed` arriving on the clone's machine
as `~/moxi-timed-host-a`, on the clone's machine (the first line only when machines is
installed and its record holds a machine) and then on the host:

```sh
moxi machines add host-a --reach none --os linux
uv run --locked moxi-dev timed schedule --machine alpha --stamp --take host-a=~/moxi-timed-host-a
uv run --python 3.12 --locked moxi-dev timed schedule --machine host-a --record-dir ~/moxi-timed
```

The host needs uv with its Python 3.12, git on its PATH (some timed tests build temporary
repositories), and linger on Linux, so its timer fires while no one is logged in; a
Windows host is set up the same way, with automatic sign-in in place of linger. On a test
host, start `schedule` with `uv run --python 3.12 --locked`: without `--python`, uv builds
the synced tree's own `.venv` on the newest Python it has, where a locked package may have
no wheel, before any moxi-dev code runs. On the clone's machine `uv run --locked` is
enough, since there it uses the clone's own environment as it is, and `--python` would
rebuild it.

## The check's workers

`moxi-dev check` runs each picked package's tests in a pytest session of its own, spread
over `-n N` workers: N is the CPUs the check may run on, at most `MOXI_TEST_WORKERS` when
that is set, and never less than one. The session hands its tests out by pytest-xdist's
work stealing (`--dist worksteal`). Each worker starts with an even, contiguous share of
the tests, and one that runs out takes half of what the busiest worker has left. Slow
tests that sit in neighbouring files, such as a package's browser tests, are spread over
every worker instead of queued on the one or two that drew them while the rest wait.
A package whose browser tests run takes at most 6 workers when its declarations name
Playwright or `moxi-ui[testing]`, since each of its workers keeps a Chromium of its own
until it exits. A package found only by a `browser` marker keeps all N.

## The memory cap

`moxi-dev check` (any form but `--only`) runs its steps in a `systemd-run --user --scope`
of its own, with MemoryHigh, MemoryMax and no swap, so a check that runs away is
throttled and then ended alone, and the rest of the machine goes on. The `moxi-dev` you
started stays outside the scope and watches it once a second.

- **The figures.** By default MemoryHigh is 4928 MiB plus 384 MiB per worker and
  MemoryMax is 1536 MiB above it: 8000 and 9536 MiB at 8 workers, 11072 and 12608 at 16.
  Lowering `MOXI_TEST_WORKERS` lowers both. `MOXI_TEST_MEMORY_HIGH_MIB` and
  `MOXI_TEST_MEMORY_MAX_MIB` (whole MiB, 64 or more, the high below the max) replace
  them; `MOXI_TEST_MEMORY_MAX_MIB=none` runs the check with no scope. A max set below
  the default max but above the default high (9536 and 8000 MiB at 8 workers) prints a
  warning and runs anyway. A max set at or below the default high, with no
  `MOXI_TEST_MEMORY_HIGH_MIB`, exits 2 before anything runs: MemoryHigh must sit below
  MemoryMax, and the default high would not. To go that low, set both, the high below
  the max (`MOXI_TEST_MEMORY_HIGH_MIB=5000 MOXI_TEST_MEMORY_MAX_MIB=6000`).
- **What counts.** The memory a check can't give back: anonymous, shared and kernel
  memory, less the slab the kernel can reclaim. Page cache doesn't count.
- **The end.** The line is 95 % of MemoryHigh. A check that holds at or above its line
  for 5 s while pressed against MemoryHigh is ended, exit 1, with a line naming the unit
  and its figures; one that reaches MemoryMax first is killed by the kernel and named the
  same way. A check that stays under its line is never ended by the cap, however slow.
- **The last line** gains a memory field: `memory peak 5.7G, held 5.0G, line 7.4G, high
  7.8G, max 9.3G, stalled 0.4s`. A check that held 90 % of its line, or waited on memory
  for 10 s or more, prints a warning before it.
- **No scope** is made off Linux, where `CI` is set, or where there is no systemd user
  manager with the memory controller; the memory field says `not capped (<why>)`. Where
  one is expected and can't be made, the check exits 2.
- **Signals.** Ctrl-C, SIGTERM or SIGHUP prints the scope's memory state at once, stops
  the scope, and ends the check by the same signal. A process a test left running is
  ended before the summary.

Once the scope's unit is gone, however the check ended, the `moxi-dev` you started
sweeps what test runs left (`moxi_dev.temp.sweep`); a unit still there 5 s after the
end leaves its temp to the next run's own sweep.

`moxi-dev cap -- CMD ...` runs any command the same way and ends with
`moxi-dev cap: memory ...`; a `moxi-dev check` inside it uses the cap's scope. Its
command is a check too: its tests keep their temp on disk (`MOXI_TEST_TEMP=ram` reaches
it as `disk`, with a line saying so), and once the command has ended the cap sweeps,
with or without a scope.

## The bound on each package's run

Each package's test run in `moxi-dev check` ends at a wall-clock bound: 900 s, or the
seconds `MOXI_TEST_SUITE_BOUND_S` gives (a number above 0; any other value exits 2). A
run that reaches it is ended with every process under it (its process group on Linux and
macOS, its job on Windows), and the check prints
`moxi-dev check: <package>: its tests ran past their <bound> s bound, ...`, fails that
package and goes on with the rest. The summary line gives that package as
`<package> fail <seconds>s ended at its bound`.

A check whose only failures are packages ended at their bound exits 75 (EX_TEMPFAIL,
"try again later"), not 1: the machine, not the change, failed it, so a caller such as a
merge queue checking a merged tree can run it again later instead of refusing the
change. When anything else failed too (a test in another package, a static step, the
lock, an import rule) the check exits 1, as for any failure, and a check ended for
memory exits 1 as before. CI reads every exit but 0 as a failure, so nothing changes
there. The modes that run no suite keep their codes: `--pick`, `--static` and `--only`
never exit 75.

Ten seconds before the bound (at most half of it), each process of the run still going
(under xdist the controller and every worker) writes all its threads' stacks, as
`faulthandler` prints them, to `.moxi-dev/run/<package>.stacks/<worker>-<pid>.txt` under
the root, and the line names that folder. A thread of the kit's own writes them holding
the GIL, so the dump can't crash a process whose threads are running Python at that
moment (faulthandler's own timer reads the frames without the GIL, which segfaults on
CPython 3.12); a failed or errored test earlier in the process doesn't stop it, and a
process stuck in C code that never lets go of the GIL writes nothing. A run that ends in
time leaves no such folder, and the next check removes it. The test kit does the writing,
so it works in any package that loads
`moxi_dev.testing`: `MOXI_TEST_STACKS=<dir>` and `MOXI_TEST_STACKS_AT=<seconds since the
epoch>` arm it in a run started by hand too.

The run ends with the check, however the check ends. A check stopped by Ctrl-C,
SIGTERM or SIGHUP (Ctrl-Break on Windows) ends the run's tree before it exits; the
signals other than Ctrl-C give exit code 128 plus their number. The check takes only a
signal still at its default and puts each one back as it was when it ends: one it was
started ignoring stays ignored, so a check under `nohup` still outlives its terminal, and
one with a handler of its own keeps that handler. A check killed outright
(SIGKILL, or `TerminateProcess` on Windows) can do nothing itself, so the test kit in
the run's first process watches the check, named in `MOXI_TEST_PARENT_PID`, and once it
is gone ends every process under it, SIGTERM and two seconds later SIGKILL, then on
Linux and macOS its own process group, then itself: within a few seconds of the kill.

On Linux and macOS a process a test started in a session of its own is outside the
run's group and is not ended with it. After a kill outright, one whose parent ended
before the watch saw the check go has also left the tree, so it survives too, on every
system; so does the whole run if its first process is stuck holding Python's lock,
where the watch can't run.

## Browser tests

A package with a `browser` marker in its tests, or whose declarations name Playwright or
`moxi-ui[testing]`, runs those tests in `moxi-dev check` in the same session as its other
tests when Playwright's Chromium starts there. Install Chromium once with
`uv run playwright install chromium`. When it can't start, the check prints why and
leaves those tests out, even the ones `--full` or a changed path would put back, and the
summary line says so.

MIT licensed; see `LICENSE`.
