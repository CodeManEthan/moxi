# B5 build report: the CI look (ci-look), built in a cloud session

Stage B5 of the design in way-in-for-ci/design.md (v4, frozen). Branch
`claude/cloud-build-wic-b5`, from base f621d796121235551e8f5f9aa79fc283b11cc64b. Every run
below was made in this cloud container (Linux, 4 cores, Python 3.12, run as a user other
than root, under tini). Nothing was made or changed on GitHub except this branch.

Commits, in order:

| Commit | What |
|---|---|
| 9c37d77ff | cloud notes (this file's first draft, no code) |
| 541521428 | S1: ci_workflows.py and its tests |
| 21f33ad86 | S2: ci_github.py, gh_kit.py and their tests |
| c13fb176e | S3: ci_look.py, cli.py, README, CHANGELOG and their tests |
| 8c6534c5c | S3 follow-up: gh with no account signed in (exit 4) is said as such; a locked keyring held by a test |
| 9222699b9 | S1 follow-up: an event written as `null` or `~` is an event with no filter |

The two follow-ups were found reading my own code over before hand-in. The brief says to
commit each slice once; I committed each fix on its own in place of amending a pushed
commit, which the cloud prompt forbids. Each is small and tested.

The files are the design's ten, under packages/rounds: `src/moxi_rounds/ci_look.py`,
`ci_workflows.py`, `ci_github.py` (new), `cli.py`; `tests/gh_kit.py`, `test_ci_look.py`,
`test_ci_workflows.py`, `test_ci_github.py` (new); `README.md`, `CHANGELOG.md`. No other
file changed. packages/turns and packages/moxi are not touched.

## S1: what the workflow files say (541521428, 9222699b9)

**Built.** `ci_workflows.py` reads `.github/workflows/*.yml|*.yaml` at a commit (`git
ls-tree` of that folder alone, then `gitreads.Git.text_at` for each file) and answers,
for each workflow, `for_push(flow, branch, changed)` and `for_pull_request(flow, target,
changed)`: `RUNS`, `NOT_RUN`, `BY_PATHS` (runs only where the change takes in a file its
path filter names, files not given) or `NOT_KNOWN`, each with why.

- **The YAML reader is PyYAML's `BaseLoader`.** rounds depends on PyYAML already
  (`pyyaml>=6.0,<7` in its pyproject, used by gh_auth.py and the start preview). No new
  dependency. `BaseLoader` keeps every value as written, so `on` stays `on` (a YAML 1.1
  reader takes it for `true`) and a branch `2024` stays a name. Anchors and aliases are
  read as YAML reads them.
- Triggers read: `on` as a word, a list or a table; `push` with `branches`,
  `branches-ignore`, `tags`, `tags-ignore`, `paths`, `paths-ignore`; `pull_request` and
  `pull_request_target` with `branches`, `branches-ignore`, `paths`, `paths-ignore`,
  `types` (by default opened, reopened, synchronize). The patterns follow GitHub's
  cheat sheet: `*` without `/`, `**`, `?`, `+`, `[...]`, `\`, and `!` where the last
  match decides.
- Everything uncertain is `NOT_KNOWN`: a file that isn't UTF-8, isn't YAML, isn't a
  table, or has no `on` or no jobs; a pattern that can't be read; `!` patterns alone; a
  `!` in an `-ignore` list; a filter and its `-ignore` form together; a key under an
  event that isn't read here; more than 300 changed files (GitHub reads only 300); a
  `workflow_run` workflow. `workflow_call` alone never runs by itself.
- `decides(flow, key)` gives what decides whether a job runs: the file's `on` and
  top-level `env`, the job's `if:` and `needs`, and each job its `if:` reads
  (`needs.X`, `needs['X']`, or `needs` whole for all it needs), each one whole with
  every job it needs, all the way down. `alike(tip, target, key)` holds only where both
  give the same; a job that can't be tied to its lines, or an `if:` reading a job it
  doesn't need, is never alike. `filters_alike` compares `on`.
  `speaks_of_pull_request(job)` tells a job meant for the pull request.

**Tests.** `tests/test_ci_workflows.py`, 71 tests: every trigger the design's "triggers"
list names (no filter, `branches`, `branches-ignore`, `!` patterns, `*` against a slash,
`moxi/**`, tags only, pull request only with the target's name, a list, a word or a table
under `on`, `workflow_call` alone, a file that can't be read), `on` read as true, an
anchor, paths in and out, a file missing at the tip, and the comparison: an old `if:`
alike, and unlike for a changed `if:`, `needs`, `env`, `on`, an output that feeds the
`if:`, and the job that output comes from; `needs.*` and `toJSON(needs)` all the way
down; a job added by the build; one that can't be tied.

**For the next slice.** The look judges filters with a sample build branch name (see
Decisions). B1 should call `for_push` with the build's real branch and its changed files,
and compare the tip's files with the target's by `alike` and `filters_alike`.

## S2: what GitHub says (21f33ad86)

**Built.** `ci_github.py` reads through `gh api --hostname github.com` alone, starting gh
the CI reader's way (`ci._output`, so `ci.require_auth` checks the keyring and a failure
is `ci.ReadFailed`), and parses every page gh prints one after another.

- `read_repo(slug)`: GitHub's own full name (a renamed repo comes back renamed), its
  visibility, default branch and whether the account may push.
- `read_account()`: the login gh acts as (`gh api user`).
- `read_workflow_states(slug)`: every workflow with its state, from every page; a list
  short of GitHub's `total_count` is a failed read.
- `read_required(slug, branch)`, by section 4's three cases: `NAMED` from protection's
  required checks (with `app_id`) and the active rulesets' `required_status_checks`
  rules (with `integration_id`); `NONE` when both reads answer with none, protection
  with 404 "Branch not protected" or no required checks; also `NONE` for a free
  account's private repo, only when both reads are refused with 403 and the words
  "Upgrade to GitHub Pro or make this repository public to enable this feature" and the
  plain branch read says `protected: false` with no required checks. Everything else is
  `NOT_KNOWN` with why: any other refusal, one of the two refused for a free account,
  a plain read that says protected or names a check, `workflows`, `code_scanning`,
  `required_deployments`, and any rule type not known. Reviews, deletion, force pushes,
  linear history and signatures (`pull_request`, `deletion`, `non_fast_forward`,
  `required_linear_history`, `required_signatures`) are passed over.

**The stand-in.** `tests/gh_kit.py` writes a Python `gh` with `moxi_dev.testing.console_script`
onto PATH. It answers `gh api [--paginate] [--hostname H] PATH` from a table the test
writes, prints only the first page without `--paginate`, ends a refusal as gh does
(body on stdout, `gh: MESSAGE (HTTP N)` on stderr, exit 1), can fail with no HTTP answer,
and records every argv. Only made-up names are used.

**Tests.** `tests/test_ci_github.py`, 33 tests: each visibility, a renamed repo, the
account, a repo gh can't see and no network, `GH_HOST` set elsewhere and github.com read
all the same; case 1 by protection and rulesets with apps, rulesets alone over two
pages; case 2 by 404 and no rules, by protection without checks, and the free account's
three answers; the free refusal with the branch saying protected and naming a check, the
branch read failing, and each read refused alone; other refusals (403 integration, 404,
403 admin rights, 500), rulesets refused, a failed read; each unreadable or unknown rule
type; a non-list rules page; a branch name with a slash; workflow states over two pages
and short of the total.

**For the next slice.** `ci_github` doesn't read runs, check runs or statuses: that is
B1's. `refusal_of` turns a `ci.ReadFailed` into its HTTP status and message.

## S3: moxi rounds ci KEY (c13fb176e, 8c6534c5c)

**Built.** `ci_look.py` and one verb in `cli.py`: `moxi rounds ci KEY`. It reads the
project's root, its target (its `into`, else the branch checked out there), `origin`'s
address, and then S2's reads and S1's files at the target's commit, and prints section
1's look without the yes and without a command to turn anything on. It writes nothing:
a test compares the refs, the git config and the work tree before and after, and checks
that every gh call is a plain `gh api` read with no method or field.

    gadget is at github.com/ada-example/gadget, a private repo. gh is signed in there as ada-example.
    Its CI: .github/workflows/test.yml, which runs for every pushed branch.
    A build would wait for: test.yml, every job. GitHub requires no check for main, so Moxi goes by the workflow files.

It also says, each where it holds: the checks GitHub requires (case 1); "Moxi can't tell
which tests KEY requires: WHY." with the two ways on (case 3, the design's words);
"Not waited for when its own condition skips it: deploy, in test.yml." with the design's
line that a script or filter file is not compared; a path-filtered workflow; a workflow
that runs only for pull requests, with the line to add (`moxi/** under on: push:
branches:`); a job meant for a pull request; a workflow switched off on GitHub, with
the two ways on; no workflow for a build; an outside CI (CircleCI, Jenkins, GitLab CI,
Travis, Azure) that GitHub doesn't require; a required check that comes from a
pull-request-only workflow. Hosts: "KEY is on gitlab.com, and Moxi reads only GitHub's CI
so far." for any host but github.com, and lines of their own for an origin that is a
folder here, no origin, a root that isn't a git repo, a repo gh can't find, gh not
installed, not signed in, or a locked keyring.

`cli.py`: one block (`_declare_ci`, `_ci`) beside throughput, and one line each in
`_DECLARE` and the sorted `_VERBS`; both lists need the entry for the verb to exist.

README: a row in the command table and a section "A project's CI on GitHub". CHANGELOG:
one entry under Unreleased.

**Tests.** `tests/test_ci_look.py`, 39 tests: the design's example look; writes nothing;
the starter workflow (pull requests only) with the line to add; no workflow for a build;
a job skipped by its own condition; a job meant for the pull request; a path filter; a
workflow switched off; several workflows; case 1 and a required check from a
pull-request-only workflow; case 3 for `workflow_run`, an unreadable file and `!`
patterns alone, a refused protection read, a free refusal with a protected branch, a
free refusal of one read alone, an outside CI; `into` as the target; gitlab.com,
codeberg.org and a company host with gh never started; a bare repo in a folder as origin;
no origin; origin's address forms; gh not signed in (401 and exit 4), keyring locked, gh
missing, a repo gh can't find, a public repo, an unknown project.

The page is not changed, so no render test is added.

## Tests and the check

All runs in this container, Linux, with `-n 2` where marked, one pytest run at a time
apart from the start (see The cloud session).

| Run | Result |
|---|---|
| packages/rounds whole, at the base f621d79, `-n 2` | 68 failed, 13,458 passed, 7 skipped, 2 errors, 46:07 |
| packages/rounds whole, at 9222699b9, `-n 2` | 68 failed, 13,603 passed, 7 skipped, 53:01 |
| packages/rounds `-m browser`, Chromium: test_browser_page.py | 144 passed, 8:20 |
| packages/rounds `-m browser`, Chromium: the other seven browser files | 102 passed, 5:50 |
| test_ci_look.py, test_ci_github.py, test_ci_workflows.py, `-n 2`, five times | 143 passed each time |
| test_changelog, test_contract, test_keep_sorted, test_skill, test_module, test_references with the three new files | 199 passed, 2 skipped |
| `moxi-dev check --only names/refs/pronouns/machine/times/starts` on each slice's files, `ruff check` | pass |
| `moxi-dev check --only lint packages/rounds` | pass (3 contracts kept, deptry clean) |
| `moxi-dev check --static` at 9222699b9 | exit 0 |

**The 68 failures are the same at the base and the tip**, all in tests/test_rule.py
(`moxi rounds: error: unrecognized arguments: Q1` from `moxi rounds rule ROUND Q1 ...`).
They are red at the base too, and no file of this build reads `rule`. The base's two
errors (test_list.py and test_precheck_owed.py, a `StopIteration`) did not recur at the
tip. The tip has 145 more passes, the new tests' count.

`--static` compares with `main`. Here local `main` was the old GitHub main, 2,067 commits
behind the base, so I pointed the local `main` at the base for that run alone and set it
back after (local only; nothing pushed).

No pre-check and no `moxi rounds check` were run: the lead or the queue sends the tip.

## Decisions the design left open

1. **YAML reader: PyYAML's `BaseLoader`.** Weight: small. Forecloses nothing. rounds has
   it already.
2. **Branch filters in the look are judged by a sample build branch name,
   `moxi/build-a1b2c3`**, since the look runs before any build has a name. Weight:
   small. A filter that tells different `moxi/` names apart could answer differently for
   a real build; B1 judges the real name. Forecloses nothing.
3. **The look reads the workflow files at the target's commit in the local repo**, not
   at GitHub's head of it. Weight: small. Forecloses nothing; B1 reads at the tip and the
   target as section 4 says.
4. **A required check that comes from a pull-request-only workflow** is found only by an
   exact match of the check's name with a job's name. Matrix or reusable-workflow names
   aren't matched, so the look then says nothing about it. Weight: small. Forecloses
   nothing.
5. **A collaborator without admin rights gets "not known".** GitHub refuses the
   protection read to anyone who can't administer the repo, and the design counts any
   refusal but the free account's as case 3. I followed the design; the plain branch
   read's own summary of required checks could stand in, but that would be a new rule.
   Weight: medium, for the lead. Forecloses nothing.
6. **Rule types are strict.** Only the five that ask for no test are passed over; any
   other type, `creation`, `update` and `merge_queue` among them, is "not known", as the
   design says for a type Moxi doesn't know. Weight: medium: a repo with such a ruleset
   always reads as not known. Forecloses nothing.
7. **Outside CI files looked for**: `.circleci/config.yml`, `.gitlab-ci.yml`,
   `.travis.yml`, `Jenkinsfile`, `azure-pipelines.yml` at the top, the list section 8
   gives. Weight: small.
8. **The look exits 0 whenever it was made**, whatever it found, "not known" included;
   an unknown project exits as rounds' errors do. Weight: small; B1 can add its own exit.
9. **Words the design doesn't give** are mine, in the design's manner: the lines for no
   origin, an origin that is a folder, a root that isn't a git repo, gh missing or not
   signed in, a locked keyring, a repo gh can't find, a renamed repo, a path filter, a
   switched-off workflow, the pull-request-only workflow and the line to add, and no
   workflow for a build. Weight: small.
10. **gh "not signed in" is told by a 401, a `gh auth login` in gh's words, or exit 4**
    (gh's code for no account and no token). Weight: small.

No setting, switch or deploy step was added. No question for the operator.

## The cloud session

- **The notes copy** was at /home/user/moxi-notes: 831M, 39,510 files. Its clone time
  can't be told from here. I read: notes/designs/way-in-for-ci/cloud-prompt-b5.md,
  brief-b5-build-1.md, base-b5-1.md, note-b5.md, slices-b5.txt, lead-notes.md, and
  design.md through section 12 and the first stages of its rounds block. Nothing I was
  sent to was missing. Earlier stages' build reports: none, since B5 is the first stage.
  The b5-build.md the brief names is this file.
- **What this session could not do that a builder on the lead's computer does:**
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store here;
  - the test machines mini-2 and mac-1, and `moxi remote run`;
  - the commit step's `moxi repo rules` and its Commit-Check line: commits carry the repo's plain style and `[skip ci]`;
  - the commit and module-shaping skills: I followed CONTRIBUTING.md, whose naming, comment and keep-sorted rules the checks above hold;
  - the live read with a signed-in gh: no sign-in of the person's here;
  - Firefox, WebKit, a render set.
- **Installed or worked around:** `native-tls = true` in /etc/uv/uv.toml (a minute); the
  `checker` user, uv and the CA bundle copied, the checkout given to it, git's
  safe.directory (a minute); tini from apt (about a minute); Playwright's Chromium 1248
  linked to the preinstalled 1243 under /home/checker/.cache/ms-playwright (a minute);
  local `main` pointed at the base for `--static` and set back (no cost). Runs past 10
  minutes went to the background with a log, as the cloud prompt says.
- **One pytest at a time:** the base run of the whole suite ran in the background while
  I ran the new test files and the name checks beside it, for the first 45 minutes. From
  the tip run on, every pytest ran alone.
- **Times (UTC, Dec 31, 2026):** first command 11:22:01; last push at the end of this
  file's commit, about 13:30. Of about 128 minutes, test and check runs took about 125
  minutes of runner time: the base suite (46, in the background), the tip suite (53),
  browser (14), `--static` (6), lint, names and the repeats (about 6). I waited on them
  alone for about 75 minutes.
- **Tokens**, from /root/.claude/projects/-home-user/acc0a818-1409-5099-9234-de9f42b97384.jsonl,
  summed once per message id at 13:24 UTC: input_tokens 185, cache_read_input_tokens
  15,387,955, cache_creation_input_tokens 194,768, output_tokens 88,878, requests 97.
- Logs of the runs were under /home/checker in the container and are gone with it; the
  figures above are what they said.

## Hand-in

state: done
left: none
owed:
owed: the live read on Linux with a signed-in gh, of a public repo, nothing made or changed: a scratch project whose origin is that repo, then `moxi rounds ci KEY`, and by hand `gh api --hostname github.com repos/OWNER/NAME/branches/main/protection`, `gh api --paginate --hostname github.com "repos/OWNER/NAME/rules/branches/main?per_page=100"` and `gh api --hostname github.com repos/OWNER/NAME/branches/main`
owed: Windows (mini-2), the stand-in suite: `uv run --locked python -m pytest packages/rounds/tests/test_ci_look.py packages/rounds/tests/test_ci_github.py packages/rounds/tests/test_ci_workflows.py -n 2`, and one signed-in `moxi rounds ci KEY` of a public repo
owed: macOS (mac-1), the same: `uv run --locked python -m pytest packages/rounds/tests/test_ci_look.py packages/rounds/tests/test_ci_github.py packages/rounds/tests/test_ci_workflows.py -n 2`, and one signed-in `moxi rounds ci KEY` of a public repo
owed: Firefox: `uv run --locked python -m pytest packages/rounds/tests -m browser --browser firefox -n 2`
owed: WebKit: `uv run --locked python -m pytest packages/rounds/tests -m browser --browser webkit -n 2`
owed: `moxi rounds check moxi/way-in-for-ci B5 --wait`, sent by the lead or the queue; the builder's finish is queued by the lead

All three slices are built and pushed, S1 in 541521428 and 9222699b9, S2 in 21f33ad86,
S3 in c13fb176e and 8c6534c5c; nothing is left uncommitted. The whole rounds suite at the
tip has the base's 68 failures in test_rule.py and none of its own. No render set is
owed for this stage: it changes no page. Decisions 5 and 6 are for the lead to weigh.
