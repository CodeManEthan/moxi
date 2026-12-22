# Cloud report: estimated marks for models the table can't price

Start commit: `1b09419400053c37dc7ef7631038f3348110af32`.
Branch: `claude/cloud-umw-b1-unknown-model-warning`. Build commit: the one before this report.

## What was built, file by file (packages/usage)

- `src/moxi_usage/thresholds.py`: `unpriced(facts)` says whether a model has no price to
  mark by (unknown, input unknown, or input > 0 with no own cache-read price; input 0 is a
  price). `Estimate` (S, P, g, 1-hour share, the table the point read). `Point.estimate` is
  set by `_inputs` when the read ratio is unavailable, the model is unpriced and the calls
  state a cache read; `as_dict` leaves it out, so `restart-point` text and JSON are
  unchanged. Constants `ESTIMATED_READ_RATIO = 0.1`, `ESTIMATED_WRITE_RATIO = 1.25`,
  `ASSUMED_WINDOW_TOKENS = 200_000` with their counts in comments.
- `src/moxi_usage/estimates.py` (new): version parsing (`parse`), previous-version search
  (`previous`, an index cached per table), `choice` (own / borrowed / none, cached up to
  4096 keys per table), `apply` (fills a point's marks from an estimate, window order
  reported → own → previous → assumed; assumed caps every mark at 90 % of 200,000 except the
  hard mark), `words`, `sentence`, `record`, `sentence_of`, `reset`.
- `src/moxi_usage/mark.py`: `bound_thresholds` hands estimated points to
  `estimates.apply`; `notice_line` takes `words`; new `estimate_words(point)`; the listener's
  notice and stop carry the words; the latch gets the estimate record.
- `src/moxi_usage/stop.py`: `ESTIMATE_KEY`, `latch(..., estimate=)`, `estimate_sentence`;
  guard refusals (general, Skill, compaction, commit switch, queue fixed text) put the
  sentence after the configured text and before `(reason)`; `stop_state` reads the warn mark
  as the notice does (capped by the assumed window).
- `src/moxi_usage/marks.py`: `PurposeState.estimated` (in `--json` only when set; the text
  line gets ` (words)`); `mark()` passes the newest request's provider.
- `src/moxi_usage/ceiling.py`: scope warning and refusal carry the sentence; the scope
  marker gets an `estimate` key only when estimated.
- `README.md`, `CHANGELOG.md`: estimated marks, words, the assumed window, the stop.

## Tests added (what each proves)

- `tests/test_estimates.py` (58): parsing and its doubt cases (dated ids, brackets,
  dotted versions, more than two numbers); bare vs provider-prefixed previous rows;
  highest lower version wins, undated beats dated on a tie; only rows with a read ratio
  above 0 lend; prefix override rows never lend, exact config rows do, dated config rows
  only in their period; shipped sweep (every row's previous over the full table, a sample
  checked against tables with the row removed); only ceiling/mark/stop import estimates; a
  priced model never imports or searches; constants and `__all__`; check numbers (169k /
  215k marks); ratios from previous vs standing; 1-hour share; window order; assumed cap at
  180,000 with the stop uncapped; non-growing reader gets no estimate; input 0 → no mark
  and no words; provider-only exact row → no words; words for borrowed / standing /
  basis-only; a price table dated today or yesterday (UTC) names the config file, older
  names the command; cache per table and provider, dropped on a new table; a dated row
  taking over; whole listener flow on a patched shipped table.
- `tests/test_mark.py`: notice / crossing / stop one below and at a borrowed estimate, the
  floor, the latch record, `marks` estimated key; standing estimate with stop 5x uncapped;
  agent and parent line; row added mid-session gives the exact mark and no words;
  provider-only exact row; no cache read and launch with no mark give none; a priced model
  golden (notice, stop text, latch keys, marks text and JSON keys); `restart-point` on an
  unpriced model text and JSON unchanged. Two existing tests changed: the unknown-model test
  now expects an estimate, and the zero-floor test uses an input-0 row.
- `tests/test_stop.py`: guard stop at the estimated mark one below and at, sentence, latch,
  later refusal, fresh process; refusal after the row came in says only the basis;
  compaction past an estimated warn mark; queue text; `stop_state` capped at 180,000;
  commit past an estimated warn mark.
- `tests/test_ceiling.py`: a scope on an estimate warns and refuses with the words and keeps
  them in its marker; a priced scope keeps its words and marker.
- `tests/test_thresholds.py`: when the estimate slot is filled and when it stays empty.

## Suites run (Linux sandbox)

| Suite | Result | Wall |
| --- | --- | --- |
| usage, default markers, -n 4 | 2151 passed, 3 skipped | 28.6 s |
| usage `-m 'slow and not timed'` | 8 passed | 52.8 s |
| usage `-m browser`, -n 4 | 188 passed | 308 s |
| launcher test_queue_marks, test_recycle, test_wrapup, -n 4 | 441 passed | 11.2 s |
| usage test_bench timed, no -n, start commit | 11 failed, rest passed/1 skipped | — |
| usage test_bench timed, no -n, tip | 7–8 failed, 16 passed, 1 skipped | — |
| `moxi-dev check --static` | exit 0 | 320 s |
| `moxi-dev check --only lint` | one failure, see below | — |

Five-times runs, -n 2: `test_estimates.py` (uses a subprocess) 58 passed each time
(1.41, 2.63, 2.33, 1.05, 1.07 s); the new mark/stop/ceiling/thresholds tests 20 passed each
time (1.1–1.4 s). No other new test waits on time, a process or a socket.

Timed readings (ms, 6 runs each), start → tip: listener marked 0.92–1.75 → 0.88–1.54;
large result 1.19–2.22 → 1.32–1.61; off 0.0003–0.0006 both; ceiling judge 0.39–0.74 →
0.39–0.55; guard declarations 22.5–30.5 → 2.6–25.5; guards import 70–97 → 34–67.

## Failures and causes

- Timed bench budgets (index, terms, import) fail at both start and tip on this machine,
  more at start than at tip: machine-bound, not this change. "first pass after the upgrade"
  fails at both.
- Lint: deptry's `_wmi` finding in `packages/moxi-dev/tests/test_kit.py`, present at start;
  usage lint passes.

## Scan

`moxi publishing scan --ci --rev HEAD --from 1b0941940…`: see the final message for the exit
code (run after this report was committed).

## Decisions

- Constants: read 0.1 = median of the 1,660 shipped rows with their own cache-read price and
  input > 0 (also 0.1 over the 1,560 with a window and the 1,390 with a window ≥ 200,000);
  write 1.25 = median of the 530 rows with their own cache-write price (5-minute, else
  1-hour) and input > 0. At tip 418 of 3,336 shipped rows would borrow (sweep 0.03 s). Minor.
- A dotted version takes one digit after the dot; two or more digits there mean no version
  and no previous row (standing ratios). Minor.
- A stop mark that is also the notice mark is one threshold; only the hard mark escapes the
  assumed-window cap. Minor.
- `Estimate` keeps the table its point read, and `apply` uses that table (the listener
  passes the session's stamp env, which is not a full layout env). Minor.
- Latch and marker record `{"model", "from"[, "provider"]}`; `from` is null for standing
  ratios. Minor; later stages reading the latch should take it as is.
- `marks.py` does not import estimates; it uses `mark.estimate_words`. `PurposeState` gains
  `estimated`. Minor.
- In stop, the commit watch's crossing tuple has four elements (ceiling keeps three). Minor.
- `bound_thresholds` returns None when it applied an estimate. Minor.
- New public names: `thresholds.unpriced`, `thresholds.Estimate`, the three constants,
  `mark.estimate_words`, `stop.ESTIMATE_KEY`, `stop.estimate_sentence`, `estimates.*`.
  No new interface number, setting, flag, verb, env variable or schema number.

Readings followed: one warn mark everywhere (guard commit switch, compaction and
`stop_state` capped by the assumed window as the notice is; only the hard mark uncapped);
own cache-read 0 with input > 0 is a price; prefix rows with both prices are priced; a
reader that doesn't grow gets no estimate and the stop takes 90 % of a known window;
`marks.mark` passes the newest request's provider inside marks.py, SessionPoint unchanged;
"today or yesterday" is UTC; the sentence follows the configured text and precedes the
reason, deny_text and warning_text unchanged, queue fixed text gets it; a stopped session
may not run the command; a later refusal after the table prices the model drops the second
half and stays latched; the latch and scope marker get one key only for an estimate;
`marks --json` gets a key on a purpose only when estimated; Crossing and StopState keep
their fields.

Nothing in the design failed to fit.

## Deploy

No step: the change ships with the usage package.

## Owed by the lead

Not run here: a real Claude Code session, Windows, macOS. Test files added or changed that
are owed on both Windows and macOS: `tests/test_estimates.py`, `tests/test_mark.py`,
`tests/test_stop.py`, `tests/test_ceiling.py`, `tests/test_thresholds.py`.
