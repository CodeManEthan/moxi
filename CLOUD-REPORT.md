effort: high

# Build report: the watch's unknown-model tell (packages/launcher)

Start commit: `9d93acdc606f27279f0780107da40695e95cdb55` (checked out directly; no fetch of
the commit was needed). Branch: `claude/cloud-umw-b2-unknown-model-tell`.

What the start commit already had: usage's interface 18 (`session_estimates`,
`SessionEstimate`) and the session's own line. None of the launcher's tell was there, so
all of it is built here. Nothing in packages/usage changed. The launcher takes no new
interface number and no store step.

## What was built, file by file

- `src/moxi_launcher/watch.py`
  - `USAGE_INTERFACE = 18`, `UNKNOWN_KEY = "unknown-model"`; `run(..., usage=LOOK)`.
  - `_pass` looks comms up once a pass (`comms_of()` at interfaces 7 through 4) whatever the
    settings, and hands it to the stuck-session check, keep-warm, the new check, the queue and
    the cold leads. A bare API passed as `comms` is taken as comms at interface 7.
  - Beside `_keep_warm`, before both early returns: on every pass that isn't a dry run,
    `retry_told(MODULE, prefix=("unknown-model",))` once, then `_unknown_models`. The three
    prefixes retried today stay where they were.
  - `_unknown_models`: for every `live.live(conn)` row with a `newest_session_id` (keep-warm
    on or off, any harness), `session_estimates(sid, harness=row.harness,
    env=api.launch_env(row))`. Each model gets the key `("unknown-model", <request id>,
    <model>)`. A key comms' teller already holds is skipped. Recipients come from
    `keepwarm.unread_recipients(row, comms_api, {"relaunch.fallback": ...})`. With
    recipients: one `tell(..., split=True, retry_reserved=True)`. With none:
    `tell_operator(..., ring=False)` at comms 7; an older comms gives a `nobody` tell and
    sends nothing.
  - `unknown_text`: `Moxi launcher: launch <id>[ in slot <slot>] (session <sid>) runs on
    <model>, which usage's price table lacks. Its context marks are <SessionEstimate.words>.`
    The operator ring line is `Moxi launcher: launch <id> runs on <model>, which usage's price
    table lacks; details in comms`, squeezed to one line and cut to 120 characters.
  - Dry run: writes, sends and retries nothing. It says `would tell <names|the operator>: …`
    (`…, but comms is not available: …` without comms) for each key comms doesn't hold, and
    gives each one in `tells`. A live pass gives its tells in `tells` too.
  - Faults: if usage is missing or older than 18, nothing is read or said. If one launch
    can't be read, the pass prints one line and the other launches go on. The exit code and
    `watch.json` don't change. A failed import or an unreadable launch log gives one line.
  - Module docstring (new "An unknown model" paragraph, the comms look-up line), the timer's
    `doc`, the help of `moxi-launcher-watch`, `Watched` and `run` docstrings.
- `src/moxi_launcher/keepwarm.py`: `_unread_recipients` is renamed `unread_recipients`
  (public, in `__all__`) because two files use it now. Both callers are changed.
- `src/moxi_launcher/cli.py`: the help and description of `moxi launcher watch`.
- `src/moxi_launcher/settings.toml`: the `doc` of `watch.enabled`.
- `src/moxi_launcher/module.py`: usage's words in `OPTIONAL`.
- `README.md`: "The watch" (opening paragraph, the broken-config paragraph, the `--json`
  line, a new "An unknown model" paragraph), the command table's watch row, and the usage row
  of the optional-modules table.
- `CHANGELOG.md`: one bullet at the top of Unreleased.
- `tests/test_watch.py`: new tests (below). The `launch()` helper takes `request_id`,
  `session_id` and `env`, with defaults, so existing callers are unchanged.

## Tests added (tests/test_watch.py) and what each proves

- `test_an_unknown_model_is_told_once_per_launch_and_model_to_the_directors`: two passes
  give one tell under `("unknown-model", "r1", model)`. It goes to the director, the policy
  director and the fallback, and not to the launch's own identity. The text is exact, there
  is no operator copy, and it shows in `tells`. A second model and a second launch on the
  same model each get their own tell, once.
- `test_with_no_recipient_the_operator_s_copy_goes_unrung_and_nothing_else`: one operator
  copy with `ring=False`, a valid ring line, and no other tell.
- `test_with_an_older_comms_and_no_recipient_nobody_is_told`: comms 6 with no recipient
  sends nothing and gives a `nobody` tell.
- `test_a_kept_unsent_tell_goes_out_on_a_later_pass[watch-off|config-unread]`: a tell comms
  kept and couldn't send goes out on the next pass, exactly once, with `watch.enabled` off
  and with a config that can't be read and nothing copied. Here comms is installed, so both
  cases ran on comms' real teller (only its `_send_as` seam is faked: `cache-unread`, then
  `sent`). Without comms the test uses a fake teller that keeps unsent tells.
- `test_every_pass_retries_the_kept_unknown_model_tells[watch-off|config-unread]`:
  `retry_told` gets the prefix `unknown-model` once a pass in both cases.
- `test_the_watch_on_keeps_retrying_its_own_prefixes_besides`: with the watch on, the order
  is `unknown-model`, then `queue-stop`, `queue-runs`, `cold-lead`.
- `test_a_session_usage_gives_no_estimate_for_is_not_told`: a Muse launch and a launch with
  no mark tell nobody, and each is asked under its own harness.
- `test_usage_s_own_reading_tells_an_unpriced_model_from_the_launch_s_own_state_home`:
  real usage reads a marks file that exists only under the launch's own
  `MOXI_USAGE_STATE_HOME`. The unpriced model is told, and the model the shipped table
  prices (`claude-opus-5-5`) is not.
- `test_a_model_the_table_prices_by_the_pass_is_not_told`: no estimate means no tell.
- `test_usage_is_read_under_the_launch_s_own_env`: usage gets exactly `api.launch_env(row)`
  and the row's harness.
- `test_without_usage_at_interface_18_a_pass_ends_as_before[older|absent]`: nothing is told
  or said, and the exit is 0.
- `test_without_comms_nothing_is_told_and_a_later_pass_with_comms_tells`.
- `test_one_launch_that_can_t_be_read_leaves_the_other_told`: one line for the launch that
  raises, the other launch is told, the exit is 0, the queue reading stands, and
  `watch.json` holds nothing of it.
- `test_a_dry_run_says_its_would_tell_and_writes_sends_and_retries_nothing`: the exact
  would-tell line with the launch id and model, the tell in `tells`/`data()`, no send, no
  retry, no record. After a live tell, a dry run gives none.
- `test_a_dry_run_without_comms_or_recipients_says_so`: says `would tell the operator, but
  comms is not available`.

Existing tests changed, and why:
- `test_the_watch_timer_is_declared_at_run_time_with_no_switch`: it pins the timer's `doc`,
  which now names the fourth check.
- `test_each_help_of_the_watch_names_its_three_checks` is now `..._its_four_checks`. It also
  asserts "a model usage can't price" in both helps.
- No other existing test changed. `test_keepwarm.py::test_an_ask_and_a_watch_pass_at_once_
  keep_one_spell_and_one_key` passes a bare comms API to `watch.run`. That failed at first,
  so the pass now takes a bare API as comms at interface 7; the test is unchanged.

No added test waits on time, a process or a socket, so the five-times rule does not apply.

## Suites run (as an unprivileged user, umask 022, UV_PYTHON=3.12)

- packages/launcher, whole suite, `-n 4`: **11930 passed, 2 skipped, 0 failed**, 351 s
  (wall 353 s), on the code as committed except for one indent and docstring reflow. After
  that reflow: test_watch, test_keepwarm, test_keepwarm_reading, test_module, test_settings
  and test_cli gave 512 passed. The first full run had 1 failure (the bare-API case above),
  which is fixed.
- tests/test_watch.py alone: 97 passed (about 3 s).
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames,
  release, pronouns, machine, times, reads all pass).
- `uv run --locked moxi-dev check --only lint`: exit 1, only for the known deptry `_wmi`
  finding in packages/moxi-dev/tests/test_kit.py (not mine). launcher's lint passes. On the
  first lint run the launcher's import contract caught my tests importing `moxi_comms` and
  `moxi_usage` directly. They now reach comms through `modules.load` and write usage's
  marks file as plain test data.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 9d93acdc606f27279f0780107da40695e95cdb55 .`
exited 0 with no findings, over both commits and the tree. My own read of the diff
found no home path but the example `/home/you`, and no machine name, user name, token
or key.

## Decisions the design left open

1. **A kept tell still goes out on a later retry when the model's numbers came in
   meanwhile.** `retry_told` is called with no `recheck`. Minor; a recheck can be added
   later, so nothing is closed off.
2. **The words.** They are exactly the lead's form, with `SessionEstimate.words` as it
   stands. The operator ring line is `Moxi launcher: launch <id> runs on <model>, which
   usage's price table lacks; details in comms`, one line, at most 120 characters, valid
   though it never rings. Minor.
3. **comms looked up every pass.** comms is now loaded at interfaces 7 through 4 on every
   pass, even with the watch and restart off. Before, such a pass loaded comms 7 only when a
   keep-warm fault had to be told. One side effect: with a comms older than 7 and the watch
   off, keep-warm's directors' tell now goes out (its operator copy still fails quietly, as
   before), where before nothing went. That is a gain, not a lost capability. Minor.
4. **A bare comms API passed to `watch.run`** is taken as comms at interface 7, so that
   existing callers passing keep-warm-style APIs keep working. Minor.
5. **Live passes skip keys comms already holds** (`told_records(key=...)`). So the teller is
   not called again every five minutes and its lines are not printed again each pass. A
   record that can't be read counts as not held, and comms' own key dedupe still holds.
   Minor.
6. **Older comms with no recipient**: no send, nothing kept, a `nobody` entry in `tells`.
   A live pass prints no line for it (it would repeat every 5 minutes); a dry run says it.
   Minor.
7. **A model id as usage gives it** is used as is in the key and the text. Minor.

Not built, as directed: no price fetch, no `prices.fetch_unknown`, and no words about either.

## Deploy steps for the lead

None: no new setting, no store, no migration, no new interface number. The timer is
unchanged; only its `doc` text changed.

## Before the local checks

- Owed on Windows and macOS: `packages/launcher/tests/test_watch.py`, the only test file
  changed.
- Owed, not mine: a real session on an unknown model started through the launcher, and a
  dry run of the watch over it (`moxi launcher watch --dry-run` should print one would-tell
  naming the launch and the model).
- The kept-tell test reaches comms' teller through the loaded API's private `_teller` and
  `_sending` attributes. It patches `_send_as`, the seam comms' own tests fake, because the
  import contract forbids importing `moxi_comms` from launcher tests. The usage test writes
  usage's marks file format (`schema: 1`, `told: [...]` under `<usage state>/marks/`) as
  test data, so a change to that format in usage breaks this test.
- No Moxi startup tool was available in this session (the user preference names one).
