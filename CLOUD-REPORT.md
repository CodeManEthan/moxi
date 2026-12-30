## Fix pass (hpf-b6-f1)

Started at `aa84e4bcd2` on `claude/cloud-build-hpf-b6`, the same files as `24b996a837`.
There was no merge: the brief's note says this fix takes none, and the cloud prompt
forbids fetching main. The fix is one commit, `6687fbb22`, on
`claude/cloud-build-hpf-b6-f1`.

- **L1 (fixed).** Edit's Save used to send the whole list from the read Edit made when it
  opened. Now it reads `/api/packages?key=` again and applies to that fresh list only the
  ticks changed on this page since the first read. A name neither page touched stays as it
  is on disk, and the names the page doesn't show stay too. If the second read fails,
  nothing is written. Edit then shows a refused-style line through `partlySaved`: "the
  list of what its agents are told about couldn't be read again, so it wasn't written; try
  Save again".
  - `packages-model.ts`: `editList(fresh, read, ticks)` returns null without both reads.
    The new constant `NOT_READ_AGAIN` holds that line.
  - `packages.ts`: `PackagesList.latest(key)` makes the read without touching the drawn
    read or its ticks, and `read()` now uses it.
  - `panel.ts`: `#saveList` calls `latest()` and stops with the line above when it gives
    null.
  - The web files were rebuilt with `npm run build`, and `npm run check` matches them.
    The CHANGELOG's Unreleased entry and the README's `/api/packages` paragraph now say
    what Save does.
  - **What stays the same:** the mark gate, no write when no tick changed, the names the
    page doesn't show, Save's order with the list last, the server route and its shape,
    and every other word on the page.
  - **The window left:** it runs from the moment the fresh `GET /api/packages` answers
    until the `POST /api/packages-set` that follows it with no other await between, so
    one local round trip, a few milliseconds. In that window a write by another page to a
    name this page didn't change would be lost. I added no lock or version for it, as the
    note says.
  - **Tests:**
    - Browser, in `tests/test_browser_packages.py`:
      `test_two_edits_saved_one_after_the_other_both_stand` (two pages: B unticks recall
      and saves, then A unticks boxes and saves, and the kept list is
      `["boxes", "recall", "audio"]`) and
      `test_a_save_that_cant_read_the_list_again_writes_nothing_and_says_so` (the second
      read is answered 500: no `/api/packages-set`, the refused line shows, the kept list
      is unchanged).
    - Both are red without the fix: I ran them on the base's built web files and the
      first sent `["boxes", "audio"]` while the second found no line.
    - Node: `web/test/packages-model.test.mjs` gets its old Edit test changed to the new
      signature and adds "Edit applies only its changed ticks to the list as read again
      at Save".
- **L2, L3:** no action, as the note says. Unchanged.
- **Citations moved:** none.
- **Decision without the skill:** I applied CONTRIBUTING.md (names, no tags, sorted
  imports). `ruff format --check` would reformat `test_browser_packages.py`, but it does
  the same on the base's copy, so the repo doesn't use it. `ruff check` passes.

Runs, all in this cloud sandbox (Linux, 4 cores, Chromium 1243 linked as Playwright's
1248):
- `uv run --locked python -m pytest packages/projects/tests -n 2`: 954 passed, 28
  skipped (24 s). `tests/test_contract.py` is part of it.
- `uv run --locked python -m pytest packages/projects/tests -m browser -n 2`: 210 passed
  (227 s).
- The two new browser tests five times at -n 2: 2 passed each time.
- `npm test` in `packages/projects/web`: 246 passed. `npm run check`: types and built
  files match.
- `uv run --locked moxi-dev check --only names packages/projects`: exit 0. `ruff check`
  on the touched Python: pass.
- `uv run --locked moxi-dev check --static`: exit 1, but only on `machine` (everything
  else passed or was not run). Its one hit was the first builder's `CLOUD-REPORT.md`, a
  home path at line 233, which is red at the base as well. This report replaces that file
  and names no such path. No code file was hit.
- `uv run --locked moxi-dev check --only lint`: sync pass, lint pass, exit 0.

New tip: the `cloud report [skip ci]` commit after `6687fbb22`. The fix's code is all in
`6687fbb22`.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the moxi checkout: 781M, 37,868
  files. I can't tell how long its clone took, because it was already there at the first
  command.
  - Files read, in `notes/designs/home-project-form/`: `cloud-prompt-hpf-b6-f1-fix.md`,
    `cloud-brief-hpf-b6-f1-fix.md`, `verify-b6-hpf-b6-vb1.md`, `note-b6.md`, `design.md`
    section 8.2, and `b6-build.md` from its cloud session section to its end.
  - Missing: no file the brief named was missing. The lead's helper scripts
    (`vm-suite.sh`, `vm-static.sh`, `mini2-turn.sh`) and the gate file aren't in the copy
    by design, and I didn't need them.
- **Not done here that a builder on the lead's computer does:**
  - the rounds commands (claim, next, check, merge-target, finish, switch): there is no
    round store here, and no switch was added;
  - the Windows (mini-2) and macOS (mac-1, mac1-vm) runs and the mini-1 runs: those
    machines don't exist here;
  - Firefox and WebKit runs, and the render set: not made here;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: neither exists
    here, so the commits carry no trailer and end with `[skip ci]`;
  - the commit skill: not here, so I followed CONTRIBUTING.md.
- **Installed or worked around:**
  - `/etc/uv/uv.toml` with `native-tls`, the `checker` user, uv, the CA bundle and tini:
    about 1 minute;
  - `npm ci` and `uv sync`: about 1 minute;
  - Playwright asked for revision 1248 and the image has 1243, so I added symlinks under
    the checker user's `.cache/ms-playwright`: about 1 minute;
  - a foreground command stops after 2 minutes, so the browser suite and the static check
    ran detached with their logs in the checker user's home.
- **Times (UTC):** first command 21:42:34. The fix was pushed at 22:02:41, and the last
  push is this report's commit, a minute or so later. Test and check runs took about 11
  of the roughly 21 minutes of wall time: the browser suite 227 s, the static check
  190 s, lint 46 s, the repeats 35 s, the plain suite 27 s.
- **Tokens**, taken at 22:02:46 UTC from this session's transcript, one count per message
  id: input 90, cache read 4,428,346, cache creation 91,180, output 20,449, over 48
  requests.

## Hand-in

state: done
left: none
owed: Windows run on mini-2, in the checkout: `uv run --locked python -m pytest packages/projects -n 2` (the browser tests skip off Linux)
owed: macOS run on mac-1, in the checkout: `uv run --locked python -m pytest packages/projects -n 2`
owed: Firefox run: `uv run --locked python -m pytest packages/projects/tests/test_browser_packages.py packages/projects/tests/test_browser_panel.py -m browser -n 2 --ui-browser firefox`
owed: WebKit run: the same command with `--ui-browser webkit`
owed: the render set at the tip: in `packages/projects`, `uv run --locked python -m pytest -m render --ui-shots DIR` (the Edit picture `projects:edit/Beta_1.2` is drawn by the changed page.js)
owed: the check at the tip: `moxi rounds check moxi/home-project-form B6 --wait`

L1 is fixed in `6687fbb22`, with two browser tests and one model test, each red without
the fix. Nothing is left uncommitted. The lead queues the re-check and the finish.
