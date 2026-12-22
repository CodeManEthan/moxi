effort: high

# Report: Gemini 4 Neon's price in usage's model table

- Start commit: `5c1efcae1554473647340c092f1562ed313a7598`. It had no `gemini-4-neon` row, in
  the supplement or in `models.json`.
- Branch: `claude/cloud-up-b8-price-gemini-neon`. Build commit: `8b6a240bcd6e740d73f570982454682a4a7ebf9b`.
- Pricing page: **not reached.** `aistudio.google.com` and `ai.google.dev` both failed DNS
  here (`getaddrinfo ENOTFOUND`), because this sandbox's network doesn't allow them. The
  row uses the figures in the design, with `as_of = "2026-12-22"`.
- How the table was made: **with the converter**, `tools/models_from_litellm.py`. The snapshot
  was fetched from LiteLLM's commit `ab3f6caddcd096b820359a7ae2829e9440b77c4f` into a
  temporary folder outside the repo. Its sha256 was
  `801b38f6bec28e1b61ad49dd42ca1ea98f20248ece42f4383e35b0ac43feae07` at 3,163,324 bytes,
  which matches. I ran it with `--date 2026-10-30` and no `--url`.
  - On the unchanged supplement, `git diff` was empty.
  - With the row added, `models.json` changed by one added line, before
    `muse-wonder-1.0-contributor` in `prefixes`. The fallback script wasn't needed.

## What was built, file by file

- `packages/usage/src/moxi_usage/data/supplement.toml`: one new prefix row,
  `gemini-4-neon`, at the end of the file, under a short comment of its own. It has
  `provider = "gemini"`, input 3.0, output 15.0, cache_read 0.15, the source exactly as
  the design gives it, and `as_of = "2026-12-22"`. It has no cache-write fields, no
  `window` and no `max_output`. The file's own `as_of` at the top is unchanged.
- `packages/usage/src/moxi_usage/data/models.json`: rebuilt by the converter. The whole
  diff is this one added line:

```
+    "gemini-4-neon": {"cache_read": 0.15, "input": 3.0, "output": 15.0, "provider": "gemini", "provenance": {"source": "supplement", "supplement": [{"fields": ["cache_read", "input", "output", "provider"], "source": "Google AI Studio's pricing page (aistudio.google.com/docs/pricing): Gemini Neon (gemini-4-neon), Standard, $3 input, $0.15 cached input and $15 output, thinking tokens included, per million tokens; implicit caching only, and no cache-write price", "as_of": "2026-12-22"}]}},
```

- `packages/usage/tests/test_models.py`: a new section, "Antigravity's Gemini 4 Neon", after
  Grok's and Muse's section and before Pi's. Details are under "Tests added" below.
- `packages/usage/CHANGELOG.md`: one bullet at the top of `## Unreleased`. It says the
  table now knows Neon's Standard prices under every thinking-level id, and that cost
  reports used to count Antigravity's Neon tokens as unpriced. No other line changed.

No code was changed, and there is no new setting or interface number. The README is
unchanged.

## Tests added (all in tests/test_models.py)

1. `test_each_gemini_4_neon_id_is_priced_by_the_prefix_row`, with 15 parameter sets: the
   ids `gemini-4-neon`, `-low`, `-medium`, `-high` and `-xhigh`, each asked with provider
   None, `gemini` and `google`. Antigravity's reader records `google`.
   - Each id resolves at step 6, the prefix step, to the row `gemini-4-neon` with
     provider `gemini` and `priced`, at input 3, output 15 and cache read 0.15.
   - `cache_write_5m` and `cache_write_1h` are UNKNOWN, and `provenance.filled == ()`, so
     no provider default filled a price.
2. `test_another_gemini_4_model_keeps_its_own_row_and_a_near_id_is_not_neon`:
   - `gemini-4-argon` asked with provider `gemini` resolves at step 3 to
     `gemini/gemini-4-argon` at 2 / 10 / 0.1.
   - The bare `gemini-4-argon` stays unknown (step 7).
   - `gemini-4-neo` is unknown, with or without a provider.
3. `test_the_gemini_4_neon_row_comes_from_the_supplement_with_its_source_and_date`:
   - The row's provenance source is `supplement`, with one citation dated 2026-12-22 whose
     source names `aistudio.google.com`.
   - Its fields are `["cache_read", "input", "output", "provider"]`, and they are exactly
     the row's own keys.
4. `test_a_report_over_an_antigravity_session_on_neon_prices_every_token`:
   - The test writes an Antigravity transcript to `tmp_path` (bytes with `\n`, so it
     doesn't depend on the OS). The transcript has two `PLANNER_RESPONSE` steps on
     `gemini-4-neon-high` with cache reads.
   - It reads them through sessions' reader (`sessions.Source` and `sessions.records`) and
     makes request rows with `store.request_row`. It writes them into the test's index the
     way the pass does (`upsert_file`, `upsert_requests`, `claim`), then runs
     `reports.models_report` over the shipped table.
   - The report has 0 unpriced tokens and no unpriced model.
   - The cost equals the sum worked out by hand: (1,700 × 3 + 70,000 × 0.15 + 3,300 × 15)
     / 1e6 = $0.0651.
   - `unknown_rows == 2` and `complete` is False, because Antigravity records no
     cache-write count. The test asserts this as it is.

**At the start commit's table**, with the old `models.json` copied in place: 17 failed and
1 passed. The one that passes is test 2, the Argon and near-id check. It guards against
the new row catching too much, so it passes on the old table as well.

No test waits on time, a process or a socket, so no five-times run was needed. No
existing test was changed: none counts the table's prefix rows.

## Suites run (packages/usage, as an ordinary user, umask 022, UV_PYTHON=3.12)

| Run | Result | Wall time |
| --- | --- | --- |
| New tests only (`-k "neon or gemini"`) | 18 passed | under 1 s |
| Whole suite, its default selection (`-n 4`) | 2092 passed, 3 skipped, 0 failed | 30 s |
| Browser tests (`-n 4 -m browser`) | 188 passed, 0 skipped, 0 errors | 336 s |

- For the browser run, `PLAYWRIGHT_BROWSERS_PATH` pointed at a folder of symlinks naming
  build 1248, since the pinned Playwright wants that build and 1243 is installed.
- I also ran the opt-in `slow` timing benchmarks in `tests/test_bench.py`, by accident at
  first: `-m "not browser"` replaced the package's default `-m`. A serial rerun gave 9
  failed and 21 passed. The same file at the start commit, with my changes stashed, gave
  10 failed and 20 passed with the same budgets. These are this sandbox's speed, not this
  change.

Static checks, from the repo root:

- `moxi-dev check --static`: exit 0. Every step passed: tags, refs, names, ruff, renames,
  release, pronouns, machine, times and reads.
- `moxi-dev check --only lint`: exit 1, on the known deptry finding alone:
  `packages/moxi-dev/tests/test_kit.py:868: DEP001 '_wmi'`. Usage's lint is clean: its
  import contracts are kept and deptry is clean both outside and inside tests.

## Failures and their causes

- `test_bench.py` timing budgets: this sandbox. They fail the same way at the start
  commit, and they are outside the default selection.
- Lint's `_wmi` finding: known and pre-existing, in moxi-dev, not in any file of mine.

## Scan

```
timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from 5c1efcae1554473647340c092f1562ed313a7598 .
```

Over the build commit it exited 0 with no output. I also read my own diff and found no
home path, machine name, user name, token or key. The scan is run again after this report
is committed, and the final message gives that exit code.

## Decisions the design left open

**A. `provider = "gemini"`. Minor; forecloses nothing.**
- `gemini` is LiteLLM's provider name for Google AI Studio, and the table's own Gemini
  rows use it (`gemini/gemini-4-argon` has `"provider": "gemini"`).
- No default cache multiplier hangs on it. The table's `defaults` are only `anthropic`
  and `openai`, so no cache-write price is filled; test 1 asserts this.
- Antigravity's reader records the request's provider as `google`, not `gemini`. Step 3
  then tries `google/gemini-4-neon-…`, which doesn't exist, and step 6 finds the prefix
  row. Test 1 covers `google` too.

**B. No `window` or `max_output`. Minor; forecloses nothing.**

Adding `window = 1048576` would make the model table give a window for every Neon id. It
would change three things:
- `moxi usage context` (`context.py`) would show "context N / 1,048,576 (x%)" for an
  Antigravity session instead of an unknown window. Antigravity's records report no window
  of their own.
- The context ceiling (`ceiling.py` and `thresholds`) would have a window to work from for
  a Neon session. Its warn and stop points could then fire.
- Doctor's `models.unpriced` row would stop listing Neon as "(no window)". With this
  change it lists Neon only for its window, where before it listed "no price, no window".

**C. Standard prices alone. Minor; forecloses nothing.**

An Antigravity record cannot carry a service tier:
- Antigravity's reader (`moxi_sessions/antigravity.py`, `_request`) builds its `Request`
  without `service_tier`, so the field stays at its default of UNKNOWN.
- A `flex` or `priority` tier on this row would therefore never be read for an Antigravity
  request.
- It would only matter for another harness that records Neon with a service tier.

**D. The cache-write price from 2027-01-12 ($3.75, 1.25× input). Open; major for later
accuracy.**
- The shipped table can't carry a price that starts on a day. The converter's
  `check_supplement` refuses `from` and `to` on a supplement row as unknown keys, because
  they aren't in `_ROW_KEYS`.
- A user's config `[[model]]` row does take `from` and `to`, in `settings._ROW_FIELDS`, and
  `models.Table` matches it to each request's own time. So today a user can set the dated
  price themselves.
- For Antigravity itself the write price wouldn't be read either way, since its records
  carry no cache-write count and the report already says those counts are unknown.
- This stays open.

## For the lead

- **Owed on Windows and macOS:** `packages/usage/tests/test_models.py`. The new tests use
  `tmp_path` and `str(path)`, write the transcript as bytes with `\n`, and have no
  separator or line-ending literals.
- **Deploy steps:** none. There's no config, setting or store migration; the table ships
  with the package.
- `CHANGELOG.md` is shared with other builds. My entry is one bullet at the top of
  Unreleased.
