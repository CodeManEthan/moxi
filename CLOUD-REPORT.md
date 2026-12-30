## Fix pass (trk-b6-f1)

Branch `claude/cloud-build-trk-b6-f1`, started from `71dec1b002` (the first builder's tip; the same files as `c69de011dc`). One fix commit, `43a947a91` (`fleet, uv.lock: say where fleet sits on the start list`). All runs were on Linux in this cloud sandbox (4 cores, Python 3.12), as a non-root user, each bounded with `timeout -s INT -k 30 N`, at `-n 2`, one pytest run at a time.

**The merge.** None. The brief says this pass takes no merge of main, so nothing was brought in.

**L53 (minor): fixed.** The `revision` line of `uv.lock` is back to `5`, as on main. The tracker's `turns` extra, its `moxi-turns` dev entry, the editable `requires-dist` row and `provides-extras` all stay. `git diff b297ffe -- uv.lock` now shows only those tracker entries. `uv lock --check` is clean (exit 0). The uv here (0.11.32) also leaves revision 5 in place when it runs `uv lock`, so the same tool won't undo the fix. No test is needed: this is a lock file.

**L54 (minor): fixed.** `packages/fleet/README.md:40` now says "fleet is on turns' default `start.order`, after `machines`". It names the entry that fleet comes after, not its place at the end, so it stays true when more modules are added to the end of the list. I searched every package's README and docs for the same claim, using `start.order` and "last". No other doc says a module is last. Directories says "after `notes`", machines says the list "holds `machines`", and rounds says it is not on the list, and all three still hold. Changelog lines such as turns' "`fleet` last" are dated history, so I left them. No test pins this sentence, and a docs finding needs none. I added no fleet CHANGELOG entry, because the brief says "no behaviour changes" and "change nothing else".

**Citations moved.** None.

**New tip.** The code is at `43a947a91`. This report goes on top as `cloud report [skip ci]`.

**Runs (this cloud sandbox, Linux):**

| Run | Result |
|---|---|
| `uv lock --check` | exit 0 |
| turns `tests/test_listeners.py` | 95 passed, 4.3 s |
| tracker `tests/test_start.py tests/test_setup.py tests/test_contract.py` | 31 passed, 1.0 s |
| fleet whole suite (it has no browser tests; it includes `test_contract.py`) | 142 passed, 5.0 s |
| `moxi-dev check --only names packages/fleet` | pass |
| `moxi-dev check --only lint packages/fleet` | sync pass, lint pass, exit 0 |
| `moxi-dev check --static` | exit 1, from one `machine` failure only, 182.3 s |

The one `--static` failure is `CLOUD-REPORT.md:152: machine text: home folder ...`. It is in the first builder's report text at the base, so it was red at the base as well. This report replaces that file and names no home folder. Every other row passed: tags, refs, names, ruff, release, pronouns, times, reads and starts. No Python file was touched, so ruff had nothing new to see. The tracker suite was not run again in full, because no tracker file changed.

**Decisions without the skills.** There is no commit skill or `moxi repo rules` here. I committed in the repo's style with `[skip ci]` and no trailers. There is no module-shaping skill here either. This pass adds no public surface: it changes one doc sentence and one lock header.

## The cloud session

**The notes copy.**
- It was beside the moxi checkout, already cloned when the session started, so I can't tell how long the clone took. It is 752M, with 36,230 files outside `.git` (36,263 with it).
- I read four files, all in `notes/designs/tracker/`: `cloud-prompt-trk-b6-f1-fix.md`, `cloud-brief-trk-b6-f1-fix.md`, `b6-build.md` and `verify-b6-trk-b6-vb1.md`, each whole.
- Nothing I was sent to was missing from the copy. The helper scripts, the gate file and the comms messages the brief cites are on the lead's computer. The prompt says they are not here, and I didn't need them to go on.

**What this session could not do that a builder on the lead's computer does.**
- The `moxi rounds` commands (claim, next, check, merge-target, finish, switch): there is no round store here. No switch was added.
- The test machines (mini-2, mac-1, mini-1, mac1-vm) and `moxi remote run`.
- The commit skill's `moxi repo rules` and its Commit-Check trailer.
- The skills the brief names (commit, module-shaping).
- Firefox and WebKit runs, a render set, and looking at a rendered picture.

**What I installed or worked around.**
- uv trust (`/etc/uv/uv.toml` with `native-tls`), a non-root test user, the CA bundle, `safe.directory` and tini from apt: about 1 minute in all.
- Playwright and Chromium were not needed, because fleet has no browser tests.
- `--static` ran past the tool's 2-minute foreground limit, and the harness moved it to the background by itself. I waited for it to finish.

**Times (UTC, 2026-12-30).**
- First command: 04:53:12.
- Fix push: 05:00:33. The report push follows at about 05:02.
- About 5 minutes of the wall time was test and check runs: `--static` took 3 minutes, names about 1, and the tests and lint under a minute.

**Tokens.** Taken at 05:00:39Z from this session's transcript under `~/.claude/projects`, summed once per message id. The figures cover the session up to that time:

| | Count |
|---|---|
| Input tokens | 46 |
| Cache read input tokens | 1,656,879 |
| Cache creation input tokens | 53,365 |
| Output tokens | 6,868 |
| Requests | 24 |

## Hand-in

state: done
left: none
owed: Windows run, from `packages/turns`: `uv run --locked --all-packages --all-extras --all-groups python -m pytest -q -n 2 tests/test_listeners.py`; from `packages/tracker`: `... -m pytest -q -n 2 tests/test_start.py tests/test_setup.py tests/test_contract.py`; from `packages/fleet`: `... -m pytest -q -n 2 tests/test_contract.py`
owed: the same three runs on macOS
owed: `moxi-dev check --static` on the lead's computer at the tip, to show the machine row passes once this report replaces the old one
owed: the queue's cloud check, the re-check of this pass, and landing

Both findings are fixed in `43a947a91`, on `claude/cloud-build-trk-b6-f1`. The worktree is clean apart from this report. Nothing of mine is still running. Firefox, WebKit and render runs are not owed: the pass changes no page and no browser code.
