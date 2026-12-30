# Build report: home-project-form, stage B4 (cloud session)

The build's base is `df140c5f06b19bce6e0499a415069aa06b610766`; branch `claude/cloud-build-hpf-b4`. No slice was on the branch at the start. The three slices are built, in the brief's order, one commit each. The whole change is in the projects package.

## S1: gh and the three routes (commit 3c92898eb)

**What it built.**
- `moxi_projects/github_new.py`, new. `run_gh` is the one function that starts `gh`, and `Gh` is the per-act wrapper the three routes use. `gh` is found on the page server's PATH first, then on the PATH in the core's record of the terminal (`moxi.terminal.read()`, `moxi.paths.which`), and runs with the PATH it was found on. Every call runs as a list of words with no shell and with stdin closed. It always sets `GH_HOST=github.com` (`GITHUB_HOST`, one constant) and `GH_PROMPT_DISABLED=1`. When `moxi.terminal.desktop_keyring_locked` says the keyring is locked, `DBUS_SESSION_BUS_ADDRESS` is set to `unix:path=<os.devnull>`. The keyring is checked once per act.
- The functions:
  - `account()` runs `gh api user --jq .login` and gives the name or None, within 5 s.
  - `name_state()` runs `gh api repos/ACCOUNT/NAME` and gives yes, no (HTTP 404) or unknown, within 5 s.
  - `create()` checks that the folder is the top of its own repo and has no `origin`. It reads the account, then runs `gh repo create ACCOUNT/NAME --private|--public --source ROOT --remote origin`, never with `--push`. The whole act has 25 s. `gh repo create` is stopped at 20 s, or at 17 s when the check was asked for. After a failure or timeout it reads the name again, which tells "refused" apart from "not_connected". When asked, it calls `mark` only with at least 3 s left, and catches `Exception` around it.
  - `answer_of()` gives the outcome as the route answers it. It adds the line that tries again (`gh repo create …`), the `git -C ROOT remote add origin …` line, and the `moxi publishing enable ROOT --github A/N` line, each built with `moxi.terminal.pasted_line`.
  - `scrub()` takes anything shaped like a GitHub token out of every `gh` line that reaches an answer.
- `page.py` and `pagehandlers.py`: three routes next to `/api/github`, in one place.
  - `GET /api/github-account` gives `{account, public_check}`.
  - `GET /api/github-name?name=` gives `{name, state}`.
  - `POST /api/github-create` takes `{key, visibility: enum private|public, public_check}` and answers `{state, repo, url, line, command, marked, enable, lines}`. `line`, `command`, `enable` and `lines[]` are marked `redact`.
  - The handlers pass `READ_S` and `CREATE_S` when they call, so a test can shorten them.
- `contributions.py`: `mark_public` is read from interface 3 on, with `getattr(target, "mark_public", None)`. It must be callable, or the entry won't load.
  - `Contributions.offers_mark_public` says whether any loaded entry offers it.
  - `Contributions.mark_public(project, github)` calls each entry that offers it and joins their lines. An answer that is not a non-empty list of strings raises `ValueError`, which the act catches as "the check couldn't be switched on".
  - The contract's docstring describes `mark_public`: it runs git and writes the repo's config. It now says that `answer`, `on_removed` and `mark_public` are the functions that may write.
- `CHANGELOG.md` has an entry. `test_page.py`'s route and mark sets list the new routes.

**Tests.** `tests/test_github_new.py`, new: 39 tests, using a stand-in `gh` (a Python script; `gh.cmd` on Windows) driven by `plan.json`, which logs every call. They cover:
- signed in, not signed in, no `gh` anywhere, and a `gh` only on the recorded terminal's PATH, which runs with that PATH;
- `GH_HOST` set to another host, and `GH_PROMPT_DISABLED`;
- a slow read inside its bound;
- a locked keyring with the token in the keyring, on disk and in the environment, for all three routes; unlocked and unknown leave the bus alone;
- yes, no and unknown for a name;
- private made and connected with no `--push` in any call, and a folder with spaces;
- refused, keeping the project, with the retry command and no token in the answer;
- made but not connected;
- a folder with an `origin` already, and a folder that is not the top of its own repo;
- a hang that ends inside the act's limit;
- a key that is not a project;
- Public with the check: it marks after the repo is made and connected, with the lines; unticked and Private mark nothing; with no package offering the check, nothing is asked;
- a mark that fails, naming the command; a repo left out keeps its line;
- the check ticked on a repo not connected, or not answered: it says the check is off;
- too little time left starts no mark;
- interface 2 passes over `mark_public`; one that is not callable won't load; one that answers out of shape raises;
- `scrub`.

**Runs (cloud container, Linux, 4 cores).**
- Baseline at the base, the whole projects suite: 953 passed, 28 skipped.
- After S1: 992 passed, 28 skipped.
- `moxi-dev check --only names packages/projects`: exit 0. `ruff check packages/projects`: clean.

**For the next slice.** The answer gives states and facts, and the form writes the words. The commands come from the server, already quoted for the server's shell.

## S2: the box on the form (commit ca52204b3)

**What it built.**
- `web/src/github-model.ts`, new. It holds the parsers for the three routes, `boxShown`, `emptyPick` (unticked, Private, check on), `checkShown`, `takenLine`, `createBody`, `askingLine` and `githubSaid`. `githubSaid` puts every row of 6.3 in the form's words, plus a lost answer (it may have acted, the check may or may not be on, and the command that shows it), and says which rows count as notices.
- `web/src/add.ts`:
  - The box sits under the lead. It shows only while the account is known and there is a Git repo to connect: a new folder of a kind whose mint is `git`, or a folder that exists and whose `has_git` is true.
  - Ticked, it shows Private and Public. With Public, the check's tick shows while a package offers the check.
  - The repo line, and the taken line from `/api/github-name`, which is read after the folder box's wait. A taken name holds the add.
  - After a done add, `POST /api/github-create` is sent with the picks the box held at the press. `sending` stays true until it answers.
- The test fixture's link (`tests/fixture/moxi_fixture/projects_link.py`) offers `mark_public`. It writes `marked.jsonl` and raises while a `mark-fails` file is there.
- The built files and the stamp are rebuilt. `CHANGELOG.md` has an entry.

**Tests.**
- `web/test/github-model.test.mjs`, new: 13 node tests covering the parsers, when the box shows, Private first, when the check's line shows, the body, each row's words, which rows are notices, the lost answer, and shell quoting.
- `tests/test_browser_home_github.py`, new; 6 browser tests at this commit:
  - the box shows once the account is read, and not while signed out;
  - ticked, Private is picked; Public shows the check ticked; Private takes it away;
  - a taken name holds the add;
  - the add, with the check ticked and unticked: the repo is made after the add, connected, marked or not, and no `--push`;
  - GitHub refusing keeps the project.

**Runs.**
- Web `npm test` in projects: 249 passed.
- Python suite: 992 passed, 28 skipped.
- `test_browser_home_projects.py` and `test_browser_home_reconnect.py` in Chromium: 47 passed. The new browser file: 6 passed.
- `npm run check` (tsc and the built files) matches. Names and ruff are clean.

**What the next slice had to know.** At this commit the form waited for `/api/github-account` together with `/api/new-folder` and `/api/projects` before it filled the parent box. With a `gh` that is slow to say "not signed in", that held up the form. S3 fixes it.

## S3: the window while GitHub is asked (commit b8c048cdd)

**What it built.**
- `add.ts`:
  - `ENDED_EVENT = "moxi-projects-add-ended"` is sent once per add that was sent, when everything the press started has ended. That is: after a refusal; after an add with no answer (a 500, an answer out of shape, or a fetch that threw, which used to escape the press); right after the hand-over when the box is unticked; else after GitHub's answer. Its `detail` is `{hasNotices, lines, key, github}`.
  - `ADDED_EVENT` is now the hand-over alone, `detail.project`. `hasNotices` moved to the new event.
  - While GitHub is asked, the form says "Added NAME. Making its GitHub repo…". Its fields are off, through an `inert` wrapper with `display: contents`. Cancel reads Close and stays enabled.
  - The account read now runs on its own and no longer holds up the form's start reads. This fixes the problem noted under S2.
- `home-projects.ts`:
  - It no longer closes on `moxi-projects-added`. On `moxi-projects-add-ended` it closes the window when there is nothing to read, and keeps it open with the lines otherwise.
  - Escape, a click outside and Close all close the window at once. While the form's `sending` is true it is only hidden: the `<dialog>` stays in the page (`kept`), so the request still follows the add and the hand-over still reaches the document. Add project shows the same window again.
  - When the add ends with the window closed, the lines show under the Projects heading (`data-part="outcome"`) with a Close button. With nothing to read and the box ticked, it says "Added NAME and made its GitHub repo."
- Tests: `tests/projects_page_kit.py` gains `signed_out_gh`, a stand-in `gh` that is signed in nowhere. Every shell made with `kit.options` now has it first on its PATH, and so does `test_browser_components.py`'s shell, so no projects browser test can run the machine's own `gh`.
- `README.md` has two new paragraphs (the box, and the window). `CHANGELOG.md` has an entry.

**Tests.** `tests/test_browser_home_github.py` gains 12 tests, for 18 in all:
- the window stays at the hand-over (the words, the fields off, Close) and closes at the end, with one end event;
- the window stays with a refusal's lines;
- without the box, the add ends right after the hand-over;
- closed early by Escape, by a click outside and by Close: the repo is still made and Home shows the outcome, which its Close clears;
- a refusal after an early close shows under the heading, and Add project shows the same window again;
- an add or a GitHub request answered with 500 ends with its line and `hasNotices` true;
- three render tests (`ui_render`): the box ticked on Private, Public with the check's line, and GitHub's refusal on the screen.

Every browser test waits for a state: an element, a request, a response, or a held route's arrival, found by round trips to the page and never by a sleep.

**Runs.**
- The whole projects browser suite in Chromium, `-m browser -n 2`. A first run, before the fix of the account read, had 211 passed and 1 failed: `test_browser_home_projects.py::test_a_press_right_after_the_name_sends_nothing_until_the_prefilled_leads_questions_show[enter]`. It failed three times out of three on its own and passes at the base. The cause was this build's: the account read held up `/api/new-folder`, and the shell's PATH had the container's real, signed-out `gh`. After the fix: **212 passed in 262 s**.
- Five repeats of `test_github_new.py`: 39 passed each time. Five repeats of `test_browser_home_github.py`, made before the last code change: 18 passed each time.
- After the fix, five more repeats of `test_browser_home_github.py`: 18 passed each time.
- The python suite: 992 passed, 28 skipped. `npm test`: 249 passed. `npm run check`: types and built files match.
- `moxi-dev check --only lint packages/projects` (deptry and import rules): exit 0. `--only names`: exit 0. `ruff check packages/projects`: clean.
- `moxi-dev check --static`: exit 0, with names, ruff, refs, pronouns, machine, times, reads and starts passing.

## Decisions the design left open

1. **Server states, form words.** `POST /api/github-create` answers with a state and facts, including the commands, which the server quotes for its own shell. The sentences of 6.3 are written in `github-model.ts`. Weight: light. It forecloses nothing; another page can word them its own way.
2. **The terminal comparison on `POST /api/github-create`.** The act runs `pagecheck.line()` with the contributions it loads, as every other write route does, and refuses with a 422 when the server would act somewhere other than the terminal. The design names no comparison for this route. Weight: light. Right after an add that passed the same check it cannot refuse in practice.
3. **Two outcomes 6.3 has no row for.** `no_repo`, for a folder that is not the top of its own Git repo (a race, or an old page), and `no_account`, for `gh` signed out when the act runs. Each says the repo wasn't made, and why. Weight: light.
4. **A `gh` failure whose second read of the name can't say** is reported as a refusal with `gh`'s line and the retry command, not as "may or may not be there". A timeout whose second read finds the repo there and connected is reported as made, with the mark not started (`marked` false when the check was asked for). Weight: light.
5. **Where only the page server's answer is lost** (a 500, or the connection broken), the form names `git -C ROOT config --get moxi-publishing.public` as "the command that shows it", since publishing has no verb that shows the public mark. Weight: medium. The lead may prefer another command; it is one string in `github-model.ts`.
6. **The "not connected" line** gives the https address (`git -C ROOT remote add origin https://github.com/A/N.git`), whatever the person's `gh` prefers. Weight: light.
7. **A press while the name's read is still out goes ahead.** If the name is taken after all, GitHub refuses and the project stays (row 2). Weight: light.
8. **Cancel stays disabled while the add itself is out**, as today. It reads Close and is enabled only while GitHub is asked. Escape and a click outside close the window at any time. Weight: light.
9. **The test kit's signed-out `gh`** is put first on the PATH of every projects browser shell made with `kit.options` and of the components test's shell, so no browser test reaches the machine's `gh` or GitHub. Weight: light; tests only.
10. **`mark_public` across several links:** each loaded entry that offers it is called in load order and the lines are joined. One that raises stops the rest, and the outcome is "the check isn't on". Weight: light; only publishing offers it today.

No new restriction or lost capability was shipped. No switch was added: nothing is off by default, and no step is needed after landing.

## Deploy steps for the lead

None: no config, preset or migration.

## The cloud session

**The notes copy.**
- It was at `/home/user/moxi-notes`, beside the moxi checkout: 780M (`du -sh`) and 37763 files outside `.git`. The clone was there before my first command, so its clone time isn't known.
- Files I read: `notes/designs/home-project-form/cloud-prompt-b4.md`, `brief-b4-build-1.md`, `base-b4-1.md`, `note-b4.md` and `slices-b4.txt` in full; `design.md`, sections 1, 6, 7, 10 and 11 and the stage's data block; `lead-notes.md`, its lines on B4 only.
- Not read: the earlier stages' build reports (`b1-build.md`, `b2-build.md`, `b3-build.md`, `b5-build.md`, `b7-build.md`, `b10-build.md`, `b11-build.md`). The code at the base was read in their place.
- Every file the brief or design named was there: none was missing.
- The repo `CONTRIBUTING.md` was read in place of the commit skill and the module-shaping skill.

**What this session could not do that a builder on the lead's computer does.**
- No `moxi rounds` command (claim, next, check, merge-target, finish, switch): there is no round store here. No switch was needed.
- No test machines: no mini-2 (Windows) and no mac-1 (macOS) runs.
- No commit step with `moxi repo rules`, and no Commit-Check trailer. Commits are under the container's identity, with `[skip ci]` as the last line.
- No skills: the commit skill and module-shaping were not available; CONTRIBUTING.md was followed instead. On module shaping I added no public surface outside projects. The new module stays in projects because only an add uses it, and the core is untouched.
- No Firefox, WebKit or `--ui-shots` render set, and no look at the pictures.

**What I installed or worked around, and what each cost.**
- uv's `native-tls` setting, a `checker` user, uv and the CA bundle copied: about 1 minute.
- `tini` from apt: under 1 minute.
- `npm ci` at the root, in the background: about 2 minutes, no waiting.
- Chromium: Playwright asked for revision 1248, and the container has 1243. I symlinked `/opt/pw-browsers/chromium-1243` and `chromium_headless_shell-1243` under `/home/checker/.cache/ms-playwright/` with the names 1248, and it launched (Chromium 159). About 2 minutes.
- The container's real `gh` at `/usr/local/bin/gh`: S1's tests keep their own PATH and record, and S3's kit change keeps the browser shells off it.

**Times (UTC).** First command 20:28:29. Last code push 21:21:11. This report's own push followed at about 21:22. Test and check runs took about 30 of the session's minutes: suites, repeats, browser runs and the static check. Most of them ran in the background while I wrote code or this report.

**Tokens.** Taken at 21:21:19 UTC from this session's transcript (`/root/.claude/projects/-home-user/<session>.jsonl`), counting each assistant message id once: input_tokens 237, cache_read_input_tokens 26,501,346, cache_creation_input_tokens 286,705, output_tokens 108,973, over 126 requests.

## Hand-in

state: done
left: none
owed: the check of the tip on the lead's machine: moxi rounds check moxi/home-project-form B4 --wait
owed: Windows run on mini-2 (gh.cmd stand-in, a folder with spaces): uv run --locked python -m pytest packages/projects/tests/test_github_new.py packages/projects/tests/test_page.py packages/projects/tests/test_contributions.py -n 2, then the whole projects suite
owed: macOS run on mac-1, including a gh that is only on the terminal's PATH: uv run --locked python -m pytest packages/projects/tests/test_github_new.py -n 2, then the whole projects suite
owed: one read of the account with the real gh on Windows and on macOS, with HOME, MOXI_HOME and the XDG folders pointed into scratch and MOXI_ANCHOR_HOME set: uv run --locked python -c "from moxi_projects import github_new; print(github_new.find_gh(), github_new.account())"
owed: the real run, which the operator must allow (one private repo made and removed on their account): with gh signed in, open Home, Add project, name moxi-b4-probe, tick "Also make a GitHub repo for it", leave Private, press Add project. Then check gh repo view ACCOUNT/moxi-b4-probe --json visibility (PRIVATE), git -C ~/projects/moxi-b4-probe remote get-url origin (the new repo), and gh api repos/ACCOUNT/moxi-b4-probe/commits (409, empty: nothing pushed). Then remove it with gh auth refresh -s delete_repo, gh repo delete ACCOUNT/moxi-b4-probe --yes, and moxi projects remove moxi-b4-probe
owed: Firefox and WebKit runs of the projects browser suite: uv run --locked python -m pytest packages/projects -m browser -n 2 --browser firefox, and the same with --browser webkit
owed: the render set and a look at its pictures: uv run --locked python -m pytest packages/projects/tests/test_browser_home_github.py -m render --ui-shots DIR (the three new shots: #projects-add-github-private, #projects-add-github-public and #projects-add-github-refused), and the render step at the tip

The three slices of B4 are built and pushed in three commits on claude/cloud-build-hpf-b4, from base df140c5: 3c92898eb (S1), ca52204b3 (S2) and b8c048cdd (S3). Nothing is left in the tree uncommitted. The builder's commission says the builder finishes; per the brief this is handed in instead, and the lead queues the finish. A note for the merge with B6, which shares page.py, pagehandlers.py and add.ts: B4's routes sit together right after `/api/github` in page.py and pagehandlers.py. In add.ts the GitHub code is in one block of methods plus small hooks in `#readStart`, `willUpdate`, `#ready`, `render` and `#press`. views.ts is not touched.
