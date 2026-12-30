## Fix pass (scf-b1-f1)

This fix pass was made in one Claude cloud session on branch `claude/cloud-build-scf-b1-f1`,
from the first cloud builder's tip `23aeab107` (the same files as `601f702348`). The fix is
one code commit, `e3ab68173` (rounds: a hand-in value is kept as typed).

**Merge:** none. The brief's note says this pass takes no merge of main, and the cloud
prompt forbids one.

**L1 (blocker), fixed.** `_key_line` now takes a list mark off only at the line's start:
`_MARK.match(line)`, then `line[m.end():]` when it matched. Before, it ran `_MARK.sub`, which
took off the first mark anywhere in the line. A value of `owed:`, `left:` or `files:` is now
kept exactly as typed, with or without a mark in front.
- I looked for the same fault in the rest of `hand_in.py`. The list-item branch already
  strips with an anchored `_MARK.match`. The bold signs come off only by `_ITEM_KEY`, which
  is anchored at the start and reads them only around the key. Nothing in the file strips
  a backtick. `_is_none`'s `rstrip(".")` only compares and never changes a stored value. No
  other place needed a change.
- New tests:
  - `test_a_value_is_kept_as_typed_whatever_mark_shaped_run_it_holds`: 84 cases. Each of
    the three keys takes four values, which hold ` -- `, `(far-2) `, `2) `, `21. `, ` + `,
    ` - `, ` * ` and `ce24ee7d77)`. Each value stands in seven fronts: bare, `- `, `* `,
    `1. `, `2) `, `- **key:**` and `**key:**`. So a mark in front and a mark-shaped run
    inside are tested together.
  - `test_a_value_ending_in_a_mark_shaped_run_and_a_list_item_holding_one_are_kept`: a bare
    `(far-2)` at a line's end, `(far-2) and ...` inside a line, a list item holding
    ` -- `, `2) ` and ` + `, and a `left:` ending in `(part 2)`.

**L2 (minor), fixed.** Both shapes now end the open item, and so do lines like them. The line
is passed over, and a key line after it is still read, so no owed run after it is dropped.
The old reader stopped there and dropped such later lines.
- First shape: an unindented line that reads as a key of its own (`_OTHER_KEY`: a
  lower-case word, a colon, then a space or the line's end) ends the item. An example is
  `proof: ... 152 passed`. The same line indented under its item is still that item's
  wrapped text. Because a space or the line's end must follow the colon, a wrapped URL
  (`https://...`) is still wrapped text.
- Second shape: under an empty `left:`, any unindented line straight under it ends the
  item. So no leftover is made up, as the lead asked.
  - An indented line, or a list item, under an empty `left:` is still its value.
- Under an empty `owed:`, a line ends the item only when it is clearly prose (`_PROSE`): it
  starts with a capital letter, ends with `.`, `!` or `?`, and holds no backtick. Every
  other line is kept as owed, by the rule that a line that could be either is kept.
  `All slices are in.` stays out. `Windows run on the far box: \`uv run pytest\`.` and
  `the Windows run of the start lines` are kept.
- An empty `files:` is not changed, since the finding names only `left:` and `owed:`.
- New tests:
  - `test_another_key_or_prose_under_an_empty_owed_is_not_owed_text`: 12 cases. They cover
    a key line under a valued item, a listed item and an empty key, and a key line with
    owed lines after it. They also cover the indented key-shaped line, the wrapped URL,
    prose under an empty `owed:`, a command line and a lower-case line that are kept, and
    an indented sentence.
  - `test_prose_or_another_key_under_left_makes_up_no_leftover`: 6 cases.
- The module docstring says the new rules.

**M1, L3 and L4:** not touched, as the brief says. Decision M1 stays as built. Prose under a
key with a value is still its wrapped text, unless that prose reads as a key line of its own.

**A test that fails without the fix:** with `hand_in.py` put back to `23aeab107` and the new
tests kept, `test_hand_in.py` gives 34 failed and 118 passed. With the fix it gives 152
passed. Every existing case reads as before.

**The survey (old reader against the build and against the fix):**
- Scope: every `*.md` under the notes copy's `notes/designs` and `notes/comms/designs`:
  30,259 files, 506 of them with a `## Hand-in` section.
- Values that lose text against the old reader: 16 reports at the build's tip, 0 at the fix.
- The fix reads 18 reports differently from the build. Each one is an L1 or L2 mend:
  - `-- uv run` is whole again in build-usual-usage b5, ui-page-connector b6,
    starter-cloud-first b2 and fewer-install-questions b1.
  - `(mini-2)` is whole again in urgency-levels b15, windows-files-on-github b1,
    flow-driver b7, fixes-turns-1 b1, home-design b25, cloud-transcripts b5, and the
    `left:` of fixes-publishing-1 b1.
  - These are whole again: `ce24ee7d77)` in doctor-words b11, `switch N2)` in
    new-lead-settings b1, `interface 21.` in start-line-per-package b12, `4c403f1685.` in
    project-github-field b1 and `slice 2 (L3)` in urgency-levels b8.
  - L2: the `way:` and `proof:` lines no longer join the scoped-check item of
    listed-fixes-comms-preview-needs-directories b1. A `tip: <sha>` line no longer joins
    the owed item of home-rows-stay-put b1.
- The shapes listed in the check report's section "What the build does" all read as before.

**Runs** (this cloud session, Linux, 4 cores, every run at `-n 2` and bounded by timeout):

| Run | Result |
|---|---|
| `test_hand_in.py` with the fix | 152 passed (3.7 s) |
| `test_hand_in.py` with the old `hand_in.py` | 34 failed, 118 passed |
| rounds' whole plain suite, `tests/test_contract.py` included | 12926 passed, 68 failed, 6 skipped (1572 s) |
| rounds' browser tests in Chromium, part 1 (`test_browser_acts`, `_answers`, `_home_feed`, `_home_pins`, `_home_questions`) | 47 passed (133 s) |
| rounds' browser tests in Chromium, part 2 (`test_browser_page`, `_round`, `_rounds`) | 181 passed (487 s) |
| `moxi-dev check --only names packages/rounds` | exit 0 |
| ruff on the two touched files | passes |
| `moxi-dev check --only lint packages/rounds` | exit 0 (sync pass, lint pass) |
| `moxi-dev check --static` | exit 1, from the old report file only (below) |

- **The 68 failures** are all in `test_rule.py`. They are the same 68 that the first builder
  found red at the base `3508609`. Neither `test_rule.py` nor the rule code reads
  `hand_in`, so they are not this pass's.
- **`--static`'s fail** is in the first builder's report file at the root, as it stood when
  the check ran: a round tag on line 3, a requirement tag on line 115 and a scratch home
  path on line 174. Every check of the code passes (names, ruff, refs, release, pronouns,
  times, reads and starts). This report replaces that file, so the same check is owed
  again at the tip.
- **Not needed:** no added test waits on time, a process or a socket, so no five repeats.
  No page's files changed, so no render set. No other package reads `hand_in`.

**Citations moved:** none. **New tip:** `e3ab68173` for the code. The report commit follows
it.

## The cloud session

**The notes copy**

- Where: `../moxi-notes`, beside the checkout. It is 757M, with 36456 files outside
  `.git`. It was cloned before my first command, so I can't tell how long the clone took.
  I changed nothing in it.
- Read whole: `cloud-prompt-scf-b1-f1-fix.md`, `cloud-brief-scf-b1-f1-fix.md`,
  `verify-b1-scf-b1-vb1.md` and `b1-build.md`.
- Read in part: the Hand-in sections of home-rows-stay-put b1, fewer-install-questions b1,
  urgency-levels b8, home-design b25 and listed-fixes-comms-preview-needs-directories b1.
- Read by script only: the Hand-in sections of the 506 reports of the survey.
- Missing: no file of the notes was missing. These were named but are not files of the
  copy, and I went on without each:
  - the helper scripts under the lead's tmp folder (`vm-suite.sh`, `vm-static.sh`,
    `mini2-turn.sh`), named in the brief's lead note;
  - the gate file `no-lane-here`;
  - the comms messages the brief cites;
  - the module-shaping and commit skills, named in the commission.

**What this session could not do**

- Run the rounds commands (merge-target, check, finish, switch). There is no round store
  here, no merge was due and no switch was added.
- Use the test machines: mini-2 (Windows), mac-1 (macOS), mini-1 and mac1-vm, or
  `moxi remote run`.
- Make the commit step: `moxi repo rules` and its Commit-Check trailer. I committed in the
  repo's style with `[skip ci]` instead.
- Use the skills. Without module-shaping or commit, I read CONTRIBUTING.md. The pass adds no
  public name, flag or parameter, only two private regexes in `hand_in.py`.
- Make Firefox and WebKit runs, or a render set.

**Installs and workarounds**

- uv's `native-tls`, the checker user, the uv binary, the CA bundle and tini: about 1 min.
- `uv sync --locked`: about 2 min, in the background while I read.
- Playwright wants revision 1248, and 1243 is preinstalled. I symlinked chromium, the
  headless shell and ffmpeg under the checker user's Playwright folder: under 1 min.
- The survey loaded the old and the built `hand_in.py` under the package's name, from
  `git show`, in a scratch folder with a throwaway home: about 3 min.

**Times (UTC, 2026-12-30)**

- First command: 07:17:03. Fix pushed: 07:22:54. Last push: the report commit, 08:12.
- Test and check runs took about 42 min of about 56 min of wall time:
  - the plain suite, 26 min;
  - browser tests, 10.5 min;
  - static and lint, 3.5 min;
  - small runs and the survey, about 2 min.

**Tokens** (this session's transcript, summed once per message id, at 08:11:14 UTC)

| Input | Cache read | Cache creation | Output | Requests |
|---|---|---|---|---|
| 87 | 4,190,971 | 88,054 | 26,386 | 46 |

These figures don't count the turns that wrote this report.

## Hand-in

state: done
left: none
owed:
- Windows run (mini-2), from the repository's root: `uv run --locked python -m pytest -n 2 packages/rounds/tests/test_hand_in.py`
- macOS run (mac-1), from the repository's root: `uv run --locked python -m pytest -n 2 packages/rounds/tests/test_hand_in.py`
- rounds' browser tests in Firefox: `uv run --locked python -m pytest -n 2 -m browser packages/rounds/tests --ui-browser firefox`
- rounds' browser tests in WebKit: `uv run --locked python -m pytest -n 2 -m browser packages/rounds/tests --ui-browser webkit`
- the static check at the tip, once this report is out of the tree or allowed: `uv run --locked moxi-dev check --static`
- the scoped check at the tip, by the lead or the queue: `moxi rounds check moxi/starter-cloud-first B1 --wait`
- `test_rule.py` is red at the base and at the tip (68 failed); it is not this pass's and needs its own fix

L1 and L2 are fixed in `e3ab68173` on `claude/cloud-build-scf-b1-f1`, and nothing is left
uncommitted. No page changed, so no render set is owed. No setting was added, so there is no
switch, and there is no deploy step. The lead queues the re-check and the finish.
