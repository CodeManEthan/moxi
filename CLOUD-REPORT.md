## Fix pass (fxu2-b1-f1)

Branch `claude/cloud-build-fxu2-b1-f1`, from `a7818904d` (the first builder's tip; the brief's `3307450e3f` names the same files). Nothing outside the scope was changed. Every point of the scope is made.

### Commit

- `c1727d5b` ui: hold the Settings scale tests whatever the timed slack is

### What changed (`packages/ui/tests/test_browser_settings_timed.py` only)

- **Point 1.** `test_a_slower_machine_scales_the_limits_by_its_measured_start`: its first line `scale(CONTROL_S * 1.5)` left `most` to `most_scale()`, which reads `timed_slack()`. At slack 2 the cap is 10 / (4 × 2) = 1.25, and at slack 3 it is 1. Now the line gives `most=4.0`, as the second line of the test does.
- **Point 2.** I went through every plain test of the file:
  - `test_a_machine_as_fast_as_the_reference_or_faster_keeps_the_plain_limits` made both its calls with no `most`. Its result was 1.0 at any slack, since the cap is at least 1. But it still read the slack, so both calls now give `most=4.0` too.
  - `test_the_scale_stops_where_a_section_would_wait_out_its_limit` already gives `most`, or an explicit slack to each `most_scale`. It is unchanged.
- **Point 3.** No limit, scale, cap or product code changed. The timed page test is unchanged. No CHANGELOG entry: the scope names only the test file, and nothing a user sees changed.

### Runs (all here: Linux, 4 cores, the cloud sandbox)

- At the base, `-m "not browser"`, with `MOXI_TEST_TIMED_SLACK=2`: **1 failed, 2 passed**. The failure is `assert 1.25 == 1.5`, the same as CI's. With `=3`: **1 failed, 2 passed** (`assert 1.0 == 1.5`). So the red is reproduced.
- At the tip, `-m "not browser"`:
  - slack unset: **3 passed, 1 deselected**
  - `MOXI_TEST_TIMED_SLACK=2`: **3 passed, 1 deselected**
  - `MOXI_TEST_TIMED_SLACK=3`: **3 passed, 1 deselected**
- At the tip, the page's timed test, `-m "browser and slow" -s`, in Chromium:
  - slack unset: **1 passed**. Drawn 799 ms, read 1732 ms, scale 1.09.
  - slack 2: **1 passed**. Drawn 791 ms, read 1740 ms, scale 1.12.
- Static checks:
  - `moxi-dev check --only names packages/ui`: exit 0.
  - `moxi-dev check --only lint packages/ui`: sync pass, lint pass, exit 0.
  - `ruff check` on the file: all checks passed.
- No whole suite was run, as the brief asks.

### For the re-check

- **Does any test of the file still depend on the slack's value?** No plain test does: every `scale` call gives `most`, and every `most_scale` call gives its slack. Only the timed page test reads `timed_slack()`, as it should, and it is out of scope.
- **Is the cap still proven?** Yes. `test_the_scale_stops_where_a_section_would_wait_out_its_limit` is unchanged and green at slack unset, 2 and 3. It covers:
  - the cap holding the scale;
  - `most_scale` reaching `CONFIG_TIMEOUT` at slacks 1 and 2;
  - the cap being 1 where the slack alone passes the limit.

## The cloud session

- **The notes copy.**
  - It was at `/home/user/moxi-notes`: 752 MB, 36,209 files outside `.git`. It was already cloned when the session started, so I can't tell how long the clone took.
  - Files I read: `notes/designs/fixes-ui-2/cloud-prompt-fxu2-b1-f1-fix.md`, `cloud-brief-fxu2-b1-f1-fix.md` and `b1-build.md`. I also searched `verify-b1-fxu2-b1-vb1.md` for the slack and the cap.
  - Files I was sent to that were not there: the comms messages the brief cites and CI job 162927512284's log. I went on from the brief's text, and the base run reproduced the red.
- **What a builder on the lead's computer does that this session could not:**
  - the rounds commands (claim, next, check, merge-target, finish, switch). There was no switch to record.
  - `vm-suite.sh` and `vm-static.sh` on mac1-vm. I ran them here instead.
  - runs on mini-2, mac-1 and mini-1.
  - the commit step's `moxi repo rules` and its trailer. Here I used the repo's message style, no trailers, and `[skip ci]`.
  - the commit skill. CONTRIBUTING.md's ways were followed in its place: only the test file changed, so there is no CHANGELOG entry and no new name.
- **Installs and workarounds:**
  - uv `native-tls`, the `checker` user, uv and the CA bundle copied, and tini from apt: about 1 min.
  - Playwright's `chromium-1248` and `chromium_headless_shell-1248` symlinked to the preinstalled 1243 builds: under 1 min.
  - Non-pytest commands ran with HOME, MOXI_HOME, XDG and MOXI_ANCHOR_HOME under `/home/checker/scratch`.
- **Times (UTC, 2026-12-30):**
  - first command 04:31:01; code push 04:34:23; last push at this report's commit, about 04:37.
  - Test and check runs took about 2 of the roughly 6 minutes.
- **Tokens:** measured at 04:35:00 UTC from this session's transcript (`/root/.claude/projects/-home-user/*.jsonl`, the newest), counting each message id once:
  - input_tokens: 27
  - cache_read_input_tokens: 781,556
  - cache_creation_input_tokens: 37,823
  - output_tokens: 5,452
  - requests: 14

## Hand-in

state: done
owed: GitHub scoped (ui) run with MOXI_TEST_TIMED_SLACK=2 (CI's): uv run --locked python -m pytest packages/ui/tests/test_browser_settings_timed.py -m "not browser" -p no:cacheprovider -q
owed: Windows (mini-2, PowerShell, from packages\ui), with $env:MOXI_TEST_TIMED_SLACK unset, then "2", then "3": uv run --locked python -m pytest tests\test_browser_settings_timed.py -m "not browser" -p no:cacheprovider -q
owed: macOS (mac-1, from packages/ui), slack unset, 2 and 3: timeout -s INT -k 30 300 uv run --locked python -m pytest tests/test_browser_settings_timed.py -m "not browser" -p no:cacheprovider -q
owed: mini-1 and mac1-vm (from packages/ui), slack unset and 2: timeout -s INT -k 30 300 uv run --locked python -m pytest tests/test_browser_settings_timed.py -m "not browser" -p no:cacheprovider -q
owed: Firefox and WebKit (Linux, from packages/ui): timeout -s INT -k 30 300 uv run --locked python -m pytest tests/test_browser_settings_timed.py -m "browser and slow" -s -p no:cacheprovider -q --ui-browser firefox ; the same with --ui-browser webkit
owed: render set: none is due, since no page's files changed
