# B5 build report: the packages a project's agents aren't told about

Stage B5 of the home project form, built in a cloud session on branch
`claude/cloud-build-hpf-b5`, from base `a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`.
The brief has one slice, the whole stage. It is built, committed and pushed.

## Slice 1: B5, the whole stage

**Commit:** `e9639b36d9cc59f508f299c62e16b4ee29fcd836`, "projects: keep the packages a
project's agents aren't told about". One package, projects.

### What it built

| Part | Where | What |
|---|---|---|
| The setting | `settings.toml`, `settings.py` | `packages.left_out`, a table from a project's key to package names, empty as shipped, with the design's label and line. The module's check refuses an entry that isn't a list of strings, a name not spelled as a module name, and two keys that name one project. `left_out_of` matches a key in any case. |
| Who may change it | `module.py`, `settings.py` | `CONFIG_FENCE = "moxi_projects.settings:left_out_changed"`. Any change of the key by anyone but the person at their terminal becomes a request through the core's hold. |
| Read back | `api.py`, `module.py` | Interface 5: `packages_left_out(key)`, the names for one project, empty for none. It reads the config, never the store. |
| The page's list | `page.py`, `pagehandlers.py` | `GET /api/packages[?key=]`: each package that has a text at a start (from turns' `start_plan`), with `short_summary`, `summary` and `ticked`; `changeable` and `note` say whether this page may change it. Empty without turns. The launcher's own entry is never listed. |
| The page's write | `page.py`, `pagehandlers.py` | `POST /api/packages-set` with `key` and `left_out` (the whole list). The terminal comparison comes first, then ui's person mark, read through ui at interface 4 (`page_person`); the page itself stays on interface 3. No mark, a ui too old for 4, or a mark that can't be read: 422 with `NO_MARK`, nothing written. |
| Remove clears it | `acts.py`, `cli.py`, `pagehandlers.py` | After the row is deleted, `acts.remove` takes the project's entry out of the table and tells the links. It never undoes the remove: what stays is said through `say`, as `warning:` lines from the command (`warnings` with `--json`) and as `warnings` in the page's answer. |
| Telling other packages | `contributions.py` | A link may offer `on_removed(project)`, read from link interface 3 on with no new number. `Contributions.tell_removed` calls each one, whatever the one before did. |
| Docs | `README.md`, `CHANGELOG.md` | A new README section, the interface line, the link line and the remove line; two CHANGELOG bullets. |

### Tests, by name

New file `tests/test_packages.py` (28 tests): the shipped default and its page fields; a
list written by hand read back; five refusals of the module's check; keys in any case and
a name counted once; interface 5 offered and interface 6 not; the API's error when the
config can't be read; the two writers (one project changed and the rest of the file
kept, another case of the key replaced, no names leaves no entry and makes no file, a
key with a dot, a bad name refused, a clear, a file that changed meanwhile read again,
giving up after three tries); the clear command and that the core takes it; **an agent's
`config set` becomes a request and writes nothing**, an `unset` too, the request used
once after a yes, the person's own change at once, another key of projects passing; the
fence's words; the announcement naming the fence; turns' own words for a module off
`start.order` held against the constant the list reads.

In `tests/test_page.py` (21 new, 3 changed): without turns no list; a turns that won't
load; **the list from turns** (asked entries, a module off the order, file and run
entries, a skipped one, the launcher left out, **with and without a short summary**); a
plan that can't be read; not ticked for **a key in any case**; `changeable` and `note`;
a config that can't be read; a page with the mark writes and clears; other projects'
lists kept; **a page without the mark refused**; a doubled mark header is no mark; **a ui
too old for interface 4 is no mark** while `/api/set` goes on; a mark that raises; a mark
that isn't `True`; the comparison before the mark; no such project and no such name; a
file that keeps changing is a 409; **a remove clears the list and calls `on_removed`**;
**it stands when the list can't be cleared**; **it stands when a link raises or can't let
go**; a refused remove clears nothing.

In `tests/test_contributions.py` (5 new): told from interface 3 on and not at 2; a link
without the function; a raise, a sentence and a wrong answer each said while the next
link is still told; a raise with a `fix` of its own; a non-callable `on_removed` won't
load.

In `tests/test_cli.py` (4 new): remove clears the list; an agent's remove clears it
without asking; remove stands and warns; `--json` carries `warnings`.

`tests/test_api.py`: the pinned interface set is now 1 to 5.

No test added here waits on time, a process or a socket, so none was repeated five
times.

### Runs, all on the cloud sandbox (Linux, Python 3.12, 4 cores)

| Run | Result |
|---|---|
| projects' plain suite at the base, `-n 2` | 842 passed, 7 skipped |
| projects' plain suite at the commit, `-n 2`, run detached | 900 passed, 7 skipped. The 7 are Windows' and macOS' own (drives, a junction, hidden files, Windows spellings). |
| projects' browser tests, Chromium, `-m browser -n 2`, in four parts by file | 48 + 39 + 52 + 44 = 183 passed, 0 failed |
| `moxi-dev check --only names packages/projects` | exit 0 |
| `ruff check packages/projects` | passed |
| `moxi-dev check --static` | exit 0: tags, refs, names, ruff, release, pronouns, machine, times, reads, starts all pass |
| `moxi-dev check --only lint` | exit 1, on another package: `lint fail (moxi-dev)`, `tests/test_kit.py:960 DEP001 '_wmi' imported but missing from the dependency definitions`. projects' own import rules and both deptry scans pass. That file is not touched here. I did not run lint at the base, so I can't say from a run that it is red there too; `_wmi` is a Windows part of Python that this Linux has no record of. |

The plain suite ran four more times while the tests were being written (4, 2, 2 and 0
failures, each of my own new tests or of a pin I then updated); the last two runs are
the ones in the table. No suite that passed was run again without a change, except the
one detached run, made to read the skip reasons.

A probe from the command line, in a scratch home under `/home/checker/scratch`: `moxi
config set projects packages.left_out '{robotics = ["machines"]}'` from a run with no
terminal exits 3, writes nothing and says "Changing `packages.left_out`, which packages a
project's agents are told about, is for the operator", with the command to run at their
own terminal. `moxi config projects show` lists the key with its doc.

### What the next stages must know

- **B7 (the launcher):** `moxi.modules.load("projects", interface=5).api.packages_left_out(key)`
  returns a tuple of names, in the order written, each once. It raises `ProjectsError`
  when projects' config can't be read. It answers `()` for a key no project has. A name
  may be one that is not installed, and may be `launcher`.
- **B6 (the form and Edit):** `POST /api/packages-set` replaces the project's whole list.
  A name the list holds that `/api/packages` does not show (a package not installed, or
  one with no text at a start) is dropped unless the page sends it back. The body is
  `{key, left_out}`; the answer is `{key, left_out}`. `GET /api/packages` needs no
  project for `key`, and ticks everything without one. `changeable` false comes with
  `note`, the words to show.
- **B8 (rounds):** offer `on_removed(project)` in `projects_link.py` at interface 3 or
  later. Return None, or one sentence naming what stayed and the command that clears it.
  A raise is caught: its `fix` attribute, when it is a string, is the fix that is said.
- The page's TypeScript does not show a remove's `warnings` yet (see the decisions).

## Decisions the design left open

Each with its weight and whether it forecloses anything. None forecloses anything unless
it says so.

1. **The write route is `/api/packages-set`.** The design names `GET /api/packages?key=`
   and no write route. Loopback's table holds one route per path, so the act has a path
   of its own. Small.
2. **The write takes the whole list for one project.** The design says the form "writes
   the list as ticked". A toggle of one name would keep names the page doesn't show; the
   whole list is simpler and B6 can send them back. Small.
3. **Which packages have a text at a start is read from `start_plan`'s words.** A module
   with a `start` row that is off `start.order` stands in `plan.skipped` with the reason
   "registers a start row but is not on start.order", and nothing else in turns' API
   tells it from a module skipped for another reason. projects keeps that string as
   `pagehandlers.OFF_ORDER`, and one test holds it against turns where turns is
   installed. **Medium:** if turns rewords it, such modules leave the list silently
   wherever that test doesn't run. A name for it in turns' API would be the sound fix;
   that is another package, so it is not built here.
4. **A name in the list must be spelled as a module name** (lower-case letters and
   digits). An unknown or uninstalled package is accepted. This is a check on a new key,
   as `chat.blocked` has its own. Small.
5. **The words for a page without the mark are projects' own** (`NO_MARK`). The design
   says "the Settings page's words for why". Settings has no one sentence to reuse: its
   refusal is built per change by the core. Mine follows it and services' own: "this
   page was signed in from a run that isn't the operator's own terminal". Small; a lead
   who wants the exact words can change one constant.
6. **The terminal comparison comes before the mark,** as every write route of the page
   has it first. Small.
7. **`acts.remove` still returns the project,** and says what stays through a new `say`
   callback, so no caller breaks. Small.
8. **A remove's `warnings` are in the one answer only, and the page does not draw
   them.** The kept outcome is written inside the delete's own write, before the lists
   are cleared, so `/api/remove-status` and a repeat of the job carry none. And no web
   file is in this stage's scope, so `page.ts` still shows a plain "removed". **Medium:**
   from the page, a list that could not be cleared is told only in the route's answer
   until a stage that changes projects' web files draws it. This is a gap for the lead,
   not a choice I can settle here.
9. **`on_removed` may return a sentence.** The design says the answer "names the list
   and the command that clears it", which only the link knows. So a link that can't let
   go returns that sentence, or raises with a `fix`. Small.
10. **The command that clears an entry by hand is a `moxi config set` of the whole
    table without it,** since no command edits one entry of a table. When the table
    can't be read, the answer names `moxi config projects check`. Small.
11. **What a remove clears is the two lists alone,** as the lead's notes say: this
    stage clears `packages.left_out` and calls `on_removed`. projects' `chat.*` keys
    stay.
12. **`packages_left_out` raises `ProjectsError`, not the core's `ConfigError`,** to
    keep the API's one error family. Small; B7 must catch it.
13. **The docs say projects keeps the list and gives it to whatever starts an agent.**
    They don't say the launcher obeys it, because no code does until B7. B7 or B6 should
    reword the setting's doc line once a launch reads it.
14. **Two more files than the design counted:** `cli.py`, which prints the warnings of
    a remove, and the new test file. 16 files in all.

**Without the module-shaping skill** (not in this sandbox), I went by CONTRIBUTING.md:
the key's name is the design's; the bool in the list's answer is a state (`changeable`);
`say` is the callback that takes a line; `by` names who made a change; new helpers sit
in projects and nothing was added to the core; no marked sorted list was added to. The
new public surface is: the setting, API interface 5 (`packages_left_out`), the link's
optional `on_removed`, two routes, `acts.remove`'s `say`, and `warnings` in two answers.

**No switch to record.** The setting is empty as shipped and nothing needs a step after
landing. No deploy step: no config, preset or store migration.

**Other packages' tests were not run.** ui's Settings page lists every module's keys, so
its browser tests will meet the new key; the queue's check runs the dependents.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout. 730M, 35,047
files outside `.git` (35,080 with it). I can't tell how long its clone took: its `.git`
was last written at 11:42:35 UTC, three seconds before my first command. Files read:
`cloud-prompt-b5.md`, `brief-b5-build-1.md`, `base-b5-1.md`, `note-b5.md`,
`b5-commission.txt`, `slices-b5.txt`, `design.md` and `lead-notes.md` (each whole), and
the lines of `design-records.md` that name B5. Files I was sent to that were not there:
none. The brief asks for the earlier stages' build reports; the folder holds none yet,
which is as expected for the first stages.

**What this session could not do that a builder on the lead's computer does:**

- The rounds commands (claim, next, check, merge-target, finish, switch): no round store
  here. Nothing needed a switch.
- The test machines: no Windows run, no macOS run.
- The commit step: no `moxi repo rules`, so the commit has no Commit-Check line.
- Skills: no module-shaping and no commit skill; CONTRIBUTING.md stood in.
- Firefox and WebKit, a render set, and a look at the pictures.

**Installed or worked around:**

- uv's trust of the system certificates, the `checker` user, uv and the CA bundle copied
  for it, tini: about 5 seconds.
- The first `uv run --locked` built the workspace: about 5 seconds. Each later run
  rebuilt 29 packages in under a second.
- Chromium: Playwright asks for revision 1248 and 1243 is installed. Linked
  `chromium-1248`, `chromium_headless_shell-1248` and `ffmpeg-1011` under
  `/home/checker/.cache/ms-playwright`: about a minute to find and link. It ran every
  browser test.
- Files I edit as root are root's: the checkout was given back to `checker` before each
  run.

**Times (UTC, 2026-12-29).** First command 11:42:38. Commit pushed 12:06:39. The report's
push follows this file. Of about 25 minutes of wall time, about 14 were test and check
runs: the static check 4 min 16 s, the browser tests 3 min 53 s, the names check 1 min
13 s, lint 47 s, eight plain suite runs of about 23 s each.

**Tokens.** From this session's transcript under `/root/.claude/projects`, each
assistant message counted once by its id, taken at 12:07:27 UTC: input 139, cache read
16,539,983, cache creation 297,609, output 72,657, in 73 requests.

## Hand-in

state: done
left: none
owed: the Windows run of projects' suite: on mini-2, in the work folder, `uv run --locked python -m pytest packages/projects/tests -n 2` under `timeout -s INT -k 30 900`
owed: the macOS run of projects' suite: on mac-1, the same command
owed: projects' browser tests in Firefox: `uv run --locked python -m pytest packages/projects/tests -m browser --ui-browser firefox -n 2`
owed: projects' browser tests in WebKit: `uv run --locked python -m pytest packages/projects/tests -m browser --ui-browser webkit -n 2`
owed: the render set and a look at its pictures: `uv run --locked python -m pytest packages/projects/tests -m render -n 2`, then the round's own render step, whose command my brief does not name
owed: the commit step's check: `moxi repo rules` in the worktree, for the Commit-Check line this commit lacks
owed: the stage's check, by the lead or the queue: `moxi rounds check moxi/home-project-form B5 --wait`
owed: lint at the base, to settle whether `moxi-dev check --only lint` is red there too: `uv run --locked moxi-dev check --only lint` at `a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`

The slice is built in commit `e9639b36d9cc59f508f299c62e16b4ee29fcd836` on
`claude/cloud-build-hpf-b5`, which starts at the base commit. Nothing of it is left in
the tree uncommitted, and nothing of mine still runs. The brief says the builder
finishes; I hand in and do not finish. Two things are for the lead: decision 8 (the page
does not draw a remove's warnings) and decision 3 (the list reads turns' wording).
