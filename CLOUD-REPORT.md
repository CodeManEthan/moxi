# B1 build report: the projects folder setting, its routes, and the first commit

Stage B1 of the new-project form, built in a cloud session on branch
`claude/cloud-build-hpj-b1`, from base `a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`.
The build is one slice, the whole stage. It is done and pushed.

## Slice 1: B1, the whole stage

**Commit:** `4a78eabaf80c63e22c4c62a80d7632eb2fc14bec`
(`projects: Add the projects folder setting and a first commit on create`). It touches the
projects package alone.

### What it built

- **The setting `projects_dir`** in `settings.toml`, beside `agents_dir`: a path, empty as
  shipped, label "Projects folder", line "Where a new project's folder goes, under its
  name. Not set: the form asks." `settings.projects_dir()` reads it the way `agents_dir()`
  does: an absolute path with `~` expanded and made normal, or None.
  `moxi config set projects projects_dir PATH` takes a folder with no code of its own: the
  core's config does it from the schema.
- **`GET /api/new-folder`** gives `parent` (the setting, or null), `home` and `separator`.
- **`POST /api/projects-dir`** takes `path`, runs the terminal comparison first, expands
  `~` with the home the comparison placed, makes the path normal and writes the setting
  through `moxi.config.set_value(..., by="ui")`. It answers in the shape of
  `/api/new-folder`. It looks at no folder and makes none.
- **`/api/folder` gains `is_empty`**: true for a directory that holds nothing, false for
  one that holds something (a dot name counts), null when the path is no directory, can't
  be listed, or didn't answer in time. The listing is asked through a pool of its own
  (`pagestat.look_dir`), only once the folder's `stat` said it is a directory, and with
  what is left of the same 0.25 s the two `stat`s have.
- **The first commit.** `acts._mint` makes one empty commit, "First commit", right after
  `git init`, so `moxi projects add --create`, the page's create and
  `moxi projects promote --create` all get it. Git runs with `user.useConfigOnly=true`,
  `commit.gpgSign=false` and `--no-gpg-sign`; hooks are not skipped. `git init` and the
  commit share the create's one time limit (30 s from a terminal, 20 s from the page).
  Before the commit, `git var` is asked for the author and the committer; when Git has no
  name and email, no commit is tried, the add still succeeds, and `Written.warnings` holds
  the one line the design gives. When the commit fails another way, the warning carries
  Git's words after "because".
- README (two new sections, "A root `--create` makes" and "The projects folder") and
  CHANGELOG.

### Tests, by name

`tests/test_projects_dir.py` (new; the setting read and written):
`test_no_setting_is_no_projects_dir`,
`test_the_setting_is_declared_as_a_path_with_its_label_and_line`,
`test_the_projects_dir_is_read_at_each_use_and_made_normal`,
`test_a_tilde_in_the_setting_is_the_home_dir`,
`test_a_relative_path_in_the_file_is_refused_at_the_read`,
`test_config_set_takes_a_dir_and_the_read_gives_it_back`,
`test_config_set_keeps_a_tilde_as_typed_and_the_read_expands_it`,
`test_config_set_refuses_a_relative_path_and_writes_nothing` (3),
`test_config_unset_takes_the_projects_dir_away`, and two that run on Windows only:
`test_config_set_takes_a_windows_dir_and_the_read_gives_it_as_windows_writes_it` (7: a
drive letter, forward slashes, `D:\` alone, a UNC parent, a UNC share's root, `~\`, `~/`)
and `test_config_set_refuses_a_windows_path_that_is_not_whole` (3).

`tests/test_page.py` (the routes):
- the folder read: `test_a_dir_that_is_missing_empty_or_has_files`,
  `test_a_dir_whose_listing_doesnt_answer_reads_null_inside_the_bound`,
  `test_a_dir_that_cant_be_listed_reads_null`,
  `test_a_dir_whose_stat_doesnt_answer_is_never_listed`,
  `test_the_listing_gets_what_the_two_stats_left_of_the_one_bound`;
- the setting given back: `test_new_dir_gives_no_parent_until_one_is_set`,
  `test_new_dir_gives_the_setting_with_its_tilde_expanded`,
  `test_new_dir_gives_no_parent_while_the_config_cant_be_read` (3);
- the setting saved: `test_the_projects_dir_sent_is_saved_and_given_back`,
  `test_a_tilde_in_the_projects_dir_sent_is_this_servers_home`,
  `test_the_projects_dir_sent_is_made_normal`,
  `test_a_relative_projects_dir_is_refused_and_nothing_is_written` (6),
  `test_a_tilde_projects_dir_with_no_home_is_refused`,
  `test_what_the_config_refuses_is_said_in_its_words_and_the_file_stays`,
  `test_the_projects_dir_is_refused_by_the_comparison_before_anything_else` (4: the store,
  no record, the home, the config folder);
- Windows only: `test_a_windows_projects_dir_is_saved_as_windows_writes_it` (7),
  `test_a_windows_path_that_is_not_whole_is_refused` (4);
- the first commit from the page, with the real git:
  `test_a_create_from_the_page_leaves_one_empty_commit_or_says_why_not` (2);
- changed: the two tests that list the routes and their marks, the four that compare a
  whole `/api/folder` answer, and `test_add_with_create_makes_the_root_and_runs_git_init`.

`tests/test_mint.py` (the first commit; the first six use the real git and no shell
script of the test's own but a hook, so they run on Windows too):
`test_a_git_mint_makes_one_empty_commit_under_the_persons_name_and_unsigned` (the person
signs every commit with a program that isn't there, and the commit is still made),
`test_a_git_with_no_name_and_email_leaves_the_repo_without_a_commit_and_the_add_stands`
(3: neither, a name only, an email only),
`test_the_first_commit_line_is_one_of_the_adds_warnings`,
`test_a_name_and_email_from_the_env_are_the_persons_own`,
`test_a_hook_of_the_persons_own_that_refuses_leaves_no_commit_and_its_words`,
`test_a_hook_of_the_persons_own_runs_at_the_first_commit`,
`test_git_is_asked_for_both_names_then_told_to_commit_with_no_guess_and_no_signature`,
`test_no_commit_is_tried_once_git_has_no_name`,
`test_git_init_and_the_first_commit_share_one_time_limit`,
`test_a_first_commit_that_runs_out_the_shared_limit_is_stopped_and_the_add_stands`,
`test_a_dir_mint_asks_git_nothing`; changed:
`test_a_git_mint_makes_the_root_with_its_parents_runs_git_init_then_adds_the_row`.

`tests/test_promote.py`: `test_a_root_promote_mints_gets_its_first_commit_as_an_adds_does`
(2); changed: `test_a_project_promoted_with_create_mints_its_root_first`.

Three existing tests held that the fake git's whole log was `init ROOT`. Git is now called
four times, so each holds the log's first line.

### Runs (all on the cloud sandbox: Linux, 4 cores, Python 3.12.3, as a non-root user)

| Run | Result |
|---|---|
| `uv run --locked python -m pytest packages/projects/tests -n 2`, at the commit's tree | 895 passed, 28 skipped, 20 s |
| the same at the base, before any edit of the tests (my first run, with the code changed) | 829 passed, 13 failed, 7 skipped: the 13 were the tests listed as changed above |
| `uv run --locked python -m pytest packages/projects/tests -m browser -n 2`, Chromium, at the commit's tree | 183 passed, 192 s |
| the new and changed tests that wait on time, a process or a thread, five times under `-n 2` (`-k "shared or share_one or runs_out or listing or doesnt_answer or never_listed or what_the_two_stats or hook or commit"` over `test_mint.py`, `test_page.py`, `test_promote.py`) | 18 passed, five times of five |
| `uv run --locked moxi-dev check --only names projects` | pass |
| `uv run --locked ruff check packages/projects` | pass |
| `uv run --locked moxi-dev check --static` | pass (tags, refs, names, ruff, release, pronouns, machine, times, reads, starts) |
| `uv run --locked moxi-dev check --only lint` | projects passes (import rules 2 kept, deptry clean). The run as a whole exits 1 on one finding in another package: `packages/moxi-dev/tests/test_kit.py:960` imports `_wmi`, DEP001. **It is red at the base as well**, with the same line; this build doesn't touch it. |

The 28 skips are the 21 Windows-only tests added here and 7 that skip at the base too
(drives, a junction, the hidden attribute, Windows spellings). No test skipped for want of
a terminal, and none was red on a time bound.

The browser suite ran twice. The first run (183 passed, 189 s) overlapped two edits of
mine that changed comments only; after it I renamed one local variable in
`pagehandlers.at_path`, so I ran the plain and the browser suites again, and the table
gives that second run.

The first names pass over the stage failed: the repo's naming rule refuses `folder` in an
identifier, so the Python names say `dir` (`new_dir`, `NEW_DIR`, `look_dir`,
`save_projects_dir`) and the route paths keep the design's words (`/api/new-folder`,
`/api/projects-dir`).

### The check

Not run here: there is no round store in this sandbox. The lead or the queue sends the tip
to the check.

### What the next stage (B2, the form) must know

- `GET /api/new-folder` answers `{parent, home, separator}`; `parent` is a full path, never
  in `~` form: the form shortens it with `home`.
- `POST /api/projects-dir` takes `{path}` and answers the same shape with the saved folder.
  Its refusals are 422s whose text is either the terminal comparison's line, or
  `projects_dir cannot be the path '<typed>'; fix: give an absolute path, or one starting
  with ~/`, or the config's own words.
- `/api/folder`'s `is_empty` is null for a missing folder too: read `exists` first. Null
  with `exists` true means the listing didn't answer or was refused.
- A create's answer carries the no-commit line in `warnings`, with the full path, not the
  `~` form the design's example shows.
- `acts.FIRST_COMMIT` is the message.

## Decisions the design left open

None of these forecloses anything; each is small unless it says otherwise.

1. **What the save of the setting compares with the terminal.** The design says "after the
   terminal comparison as `add` does". An add compares the store, the home and each
   contribution's folders. The save consults no contribution and writes projects' own
   config file, so it compares the store, the home and projects' own data, state and
   config folders (`pagecheck.line(("projects",))`). Weight: small.
2. **The page saves the expanded path.** `POST /api/projects-dir` writes the full, normal
   path, as the design says ("expands `~` ... and writes"). `moxi config set` keeps a `~`
   as typed, as the core does for every path setting. So the two leave different text in
   the file for the same folder. Weight: small.
3. **The handler refuses a path that isn't whole itself,** before the config is asked: a
   relative path, `~user`, a `~` path with no home, one with a NUL. The config's own check
   expands `~user` from the system's user list and would take it. The words follow the
   config's. Weight: small.
4. **A config that can't be read gives `parent: null`,** not a refusal, at
   `/api/new-folder`. The form then asks for a folder, and the save shows the config's own
   words. Weight: small; B2 could want the reason on the read as well.
5. **How "no name and email" is told.** `git var GIT_AUTHOR_IDENT` and
   `GIT_COMMITTER_IDENT` run under `user.useConfigOnly=true`. Any failure of one that Git
   ran to its end is taken as no name and email, since Git's words are translated and are
   never read to decide. A name without an email, or the reverse, gets the same line.
   Weight: small.
6. **The words when the commit fails another way.** The design fixes only "Git's own words
   stand after because". The line is: "No first commit was made in ROOT, because WORDS.
   Once that is put right, run `git -C ROOT commit --allow-empty -m "First commit"`." Past
   the time limit the words are mine: "git init and the commit ran past the N s they share
   and were stopped". Weight: small.
7. **The path in the warning is the full one,** quoted for the shell, not the `~` form of
   the design's example: `acts` doesn't know the page's home, and the command must paste
   back. Weight: small.
8. **A create's note is unchanged** ("made X and ran git init in ROOT"); nothing is said
   of a commit that was made. Weight: small.
9. **`is_empty` is null for a missing folder and for one that is no directory,** besides
   the design's case (no answer in time), and the listing is not asked at all while the
   folder's `stat` hasn't said it is a directory. Weight: small.
10. **A console window on Windows.** `moxi.git.run` lets Git open a console for every
    command that can sign (`commit` among them), and a caller can't switch that off. The
    first commit is never signed, so the window isn't needed, and it may flash on Windows.
    Changing it is in the core, a second package, so it is left. Weight: medium, for the
    lead; the Windows run below will show it.
11. **Without the module-shaping skill** (not in this sandbox), I went by CONTRIBUTING.md
    and the repo's line on helpers: the new public surface is the setting, the two routes
    with their shapes (`NEW_DIR`, `PROJECTS_DIR_BODY`), `settings.projects_dir()`,
    `pagestat.look_dir` and `acts.FIRST_COMMIT`. Nothing was added to projects' API
    (`api.py`) or its interface number: no second package reads the setting yet.
12. **`acts.add`'s `git_timeout` keeps its name,** though it now bounds two Git steps.
13. **`pagecheck.py` is unchanged.** Its text speaks of contributions' folders; that the
    save compares projects' own is said in `pagehandlers.py`. This keeps the stage at the
    twelve files the design counts.

**A switch, for the lead to judge.** `projects_dir` is empty as shipped, and the design
says so: "Not set: the form asks." Nothing has to be set for this stage to run as built. If
the lead counts it as a switch, the record is: `moxi rounds switch moxi/home-project-form
--key projects:projects_dir --how "moxi config set projects projects_dir ~/projects"
--needs operator --stage B1`.

**No deploy step.** No config, preset or store migration is needed.

**The design against the code at the base.** Every name the design cites for this stage
is there as written: `acts._mint`, `settings.agents_dir()`, `pagestat`, `/api/folder`,
`moxi.config.set_value`, the page's 20 s and the verb's 30 s. I found no gap or clash to
put to the lead.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout: 730M, 35,032
files outside `.git` (35,065 with it), at commit `e92d5357`. How long its clone took can't
be told from inside; its `.git` files are stamped 11:27:25 to 11:27:28 UTC. Read from it,
all under `notes/designs/home-project-form/`: `cloud-prompt-b1.md`,
`brief-b1-build-1.md`, `base-b1-1.md`, `note-b1.md`, `lead-notes.md`, `slices-b1.txt`,
`design.md` (sections 1 to 3, 10, 11 and the data block's entry for B1) and two lines of
`design-records.md` (what was not tried, and the files counted per stage). Sent to and not
there: `b1-build.md`, the earlier slices' report the brief names; none exists because no
slice was built before this one, and I went on without it. The module-shaping skill the
commission names is not a file of the copy.

**What this session could not do that a builder on the lead's computer does:**
- the rounds commands (`claim`, `next`, `check`, `merge-target`, `finish`, `switch`): no
  round store here;
- the test machines: no Windows and no macOS run;
- the commit step: no `moxi repo rules`, so the commit has no Commit-Check line;
- skills: module-shaping and the commit skill are not here;
- Firefox and WebKit, a render set, and a look at a render test's picture.

**Installed or worked around:**
- `native-tls = true` in `/etc/uv/uv.toml`, the `checker` user, `uv` and the CA bundle
  copied for it, tini from apt: 5 s together;
- the preinstalled Chromium 1243 linked under the name Playwright asks for (1248) in
  `/home/checker/.cache/ms-playwright`: under a minute;
- `uv run` rebuilt the 29 workspace packages on most runs, a few seconds each time;
- the names rule on `folder`: one static check failed and ran again, about 3 minutes;
- `moxi-dev check --only lint` takes no package name; one run lost, under a minute.

**Times (UTC, 2026-12-29).** First command 11:27:30. Push of the build commit about
12:02; the push of this report follows it. Of about 36 minutes to the build's push, about
23 were test and check runs (three static checks of about 175 s each, two browser runs of
about 190 s, three names checks of 65 s, three lint runs of 45 s, and the plain suite
and its parts).

**Tokens,** summed once per message id from this session's transcript, taken at 12:03:13
UTC, before this report was written: input 116, cache read 10,594,966, cache creation
237,870, output 57,562, in 61 requests.

## Hand-in

state: done
left: none
owed: the Windows run of the stage's tests, on mini-2, from the checkout's root: `uv run --locked python -m pytest packages/projects/tests/test_projects_dir.py packages/projects/tests/test_page.py packages/projects/tests/test_mint.py packages/projects/tests/test_promote.py -n 2`
owed: the Windows run of the package's whole suite: `uv run --locked python -m pytest packages/projects/tests -n 2`
owed: the macOS run of the package's whole suite, on mac-1: `uv run --locked python -m pytest packages/projects/tests -n 2`
owed: the browser suite in Firefox: `uv run --locked python -m pytest packages/projects/tests -m browser --ui-browser firefox -n 2`
owed: the browser suite in WebKit: `uv run --locked python -m pytest packages/projects/tests -m browser --ui-browser webkit -n 2`
owed: the render set for the projects page, since `page.py` and `pagehandlers.py` changed (nothing drawn changes), from `packages/projects`: `uv run --locked python -m pytest -m render --ui-shots DIR`, or the round's own render step at the tip
owed: the check of the tip, sent by the lead or the queue: `moxi rounds check moxi/home-project-form B1 --wait`
owed: `moxi repo rules` over the commit, which carries no Commit-Check line

The stage is built in one commit, `4a78eabaf80c63e22c4c62a80d7632eb2fc14bec`, on
`claude/cloud-build-hpj-b1`, which starts at the base `a1b34f74b9e9` and is pushed. The
done-when holds on Linux by test: `moxi config set projects projects_dir` takes a folder,
the page server gives it back and saves one sent to it, and `moxi projects add --create`
leaves a repo with one empty commit. The 21 Windows-only tests have not run anywhere yet;
a red there is a short fix. The finish is not mine: the lead queues it. Nothing of this
session is still running, and nothing was written to moxi-notes or loadout.
