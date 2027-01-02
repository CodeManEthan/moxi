# moxi-usage

Moxi's usage module answers five questions about the coding-agent sessions on a machine:

- how much of each plan window is used, and when it will run out (limits);
- whether a harness has room under a limit rule (room);
- how full a session's context is, and whether it has passed its mark (context and marks);
- whether a subagent should stop (the worker ceiling), and whether a session is past the
  stop mark its launch set (the stop);
- what the tokens cost, by day, model, session or project (the token index).

It decodes no harness file of its own: every record it reads comes through Moxi's sessions
module, in sessions' one shape.

## Install

```sh
uv tool install moxi
moxi install usage
```

If you already have Moxi, skip the first line. Run a second time, `uv tool install moxi`
takes out every module you added.

`moxi install usage` brings sessions with it. usage's optional extras are `turns` (Claude
session limit reports, Codex limits pulled from its app-server, the warn-at mark, the worker ceiling and
the stop), `projects` (a session's project in the reports), `ui` (the page), `connector`
(`refresh_usage` in the Claude apps, below) and `secrets` (the redaction `refresh_usage`
names today's dearest sessions through, which `connector` brings), `comms` (delivery of
configured limit notices) and `launcher` (a doctor check of the usage store against the
launcher's last queue observation, and an agent's own usage under `usage_cli = own`). Add
one with `moxi install usage --with <extra>`. The install asks about none of them: it ends
with a list of what is on, what is off and what isn't installed, and `moxi modules
--choices usage` shows usage's part of it again. The core's README, at
[CodeManEthan/moxi](https://github.com/CodeManEthan/moxi/tree/main/packages/moxi), covers
the `moxi` command.

## Requirements

- Python 3.12 or later, with [uv](https://docs.astral.sh/uv/) to install, on Windows, macOS
  and Linux. usage keeps times in UTC. Its commands show them in the machine's zone, and its
  page in the browser's.
- `moxi`, Moxi's core, 0.1.18 or later, and `moxi-sessions` 0.2.15 or later.
- Claude session limit reports, the warn-at mark and the worker ceiling need sessions
  running under turns 0.2.15 or later. A pulled Codex reading needs turns and `codex` on
  PATH. Idle Claude accounts need Claude Code 2.1.353 or later on PATH and a plan sign-in.
  The token index, reports, prices and stored limits need no harness running.
- `moxi usage prices update` fetches LiteLLM's price file from GitHub. A limits pull can
  reach the harness's provider. With `prices.fetch_unknown` on, usage can also fetch
  prices as described under Commands.

## Where its files live

usage writes under Moxi's per-module directories, named here by their root. On Linux and
macOS, `CONFIG/` is `$XDG_CONFIG_HOME/moxi/` or `~/.config/moxi/`, `DATA/` is
`$XDG_DATA_HOME/moxi/` or `~/.local/share/moxi/` and `STATE/` is `$XDG_STATE_HOME/moxi/`
or `~/.local/state/moxi/`.
On Windows, config is under the roaming application data folder
(`<Roaming>\moxi\config\`) and data and state under the local one
(`<Local>\moxi\data\`, `<Local>\moxi\state\`). With `MOXI_HOME` set, all three are
`$MOXI_HOME/config/`, `$MOXI_HOME/data/` and `$MOXI_HOME/state/` on every system. So
`STATE/usage/index.db` is `~/.local/state/moxi/usage/index.db` on Linux and macOS by
default. `moxi paths usage` prints the real paths.

`MOXI_USAGE_STATE_HOME=/path/to/state` replaces `STATE/` for usage alone. The index,
readings, fired marks, worker-ceiling markers, stop latches and restart point then live
under `/path/to/state/usage/`; usage's data and config roots do not move. Usage publishes
this name as `STATE_HOME_ENV` through module interface 7 so callers do not need to spell
it themselves.

## Model facts

Price, cache prices and context window come from one table, which other modules read
through `moxi_usage.api` rather than keeping their own.

The table ships in the package as `data/models.json`. It is made from a dated copy of
LiteLLM's `model_prices_and_context_window.json` by `tools/models_from_litellm.py`, which
keeps every row that prices text generation per token (LiteLLM's `chat`, `responses` and
`completion` modes alike, so a model's facts never depend on which API endpoint LiteLLM
lists it for), stores prices in dollars per million tokens, and keeps the prompt-size and
service tiers LiteLLM gives (`above_200k`, `priority`, `flex`). It adds the rows of
`data/supplement.toml`, facts LiteLLM lacks, each with its source and the date it was
read: fast-mode prices, the `[1m]` long-context window, each provider's default cache
multipliers, and rows of their own for models newer than the snapshot (Claude Fable 5.2
and Mythos 5.2, and OpenCode's free models). The snapshot's date and its file's sha256
are recorded in the table.

Three layers, a later one winning for a model id:

1. the shipped table;
2. `DATA/usage/models-snapshot.json`, written by `moxi usage prices update`;
3. your own `[[model]]` rows in `CONFIG/usage/config.toml`.

A `[[model]]` row:

```toml
[[model]]
id = "gpt-5.6-sol"
input = 4.0          # dollars per million tokens
output = 20.0
cache_read = 0.4
from = "2026-09-03"  # optional price period, matched on each request's own time
to = "2026-11-22"    # `from` inclusive, `to` exclusive
note = "promotional price"
```

`match = "prefix"` makes a row cover every id that starts with `id` (the prefix must carry
a digit, so it never covers every future model). A row that gives any price or tier
replaces all of the lower layer's prices and tiers for that model, so a cache price never
stays behind at an old rate. Such a row must give `input` and `output` too, or usage
refuses it, since it would leave the model unpriced. `window`, `max_output` and
`provider` replace only themselves.

A model id is looked up in this order, the first match winning:

1. `<synthetic>`, a harness's own stand-in for a request no model made, is free;
2. the id as it is;
3. the id under a provider prefix the table uses (the request's provider, `anthropic/`,
   `openai/`, `xai/`, `meta/`);
4. an id with a bracket suffix such as `[1m]`: the supplement's variant for that suffix
   over the base model's facts, or the base model's facts when the supplement has none;
5. the id with a date suffix (`-20251001`, `-2025-10-01`) taken off;
6. the longest prefix row, from your rows and the supplement's;
7. unknown.

Unknown is never a price of 0: the model's tokens are counted as unpriced, and every
report says so. Every answer carries its provenance: the layer, the step that matched, the
row it matched, and the date of the snapshot that row came from.

When a row gives a model's input price but not a cache price, the provider's default
multiplier fills it in (Anthropic: cache reads 0.1 of input, 5-minute writes 1.25, 1-hour
writes 2; OpenAI: cache writes billed as input), and the provenance names each field
filled that way.

A session's context window is the one the harness reported for the request when it gave
one, else the table's, else unknown.

## Limits

Every limits reading usage sees is kept for `limits.history_days` (8) in
`STATE/usage/readings.db`, so `moxi usage limits` answers with no session running:

- **Codex** readings come from its rollouts (the newest rollout is read on each call,
  and the token index's pass reads the rest) and, with turns installed, from Codex's
  app-server as turns hears it. When the newest Codex reading is older than
  `limits.codex_pull_after_s` seconds (600), `limits` asks Codex for a new one through
  turns; when it can't, it keeps the stored reading and says why, and it waits
  `limits.codex_pull_after_s` again before the next try.
- **Claude** session reports arrive through turns after each turn. They can report
  windows the direct answer leaves out, such as a model's weekly cap. With or without
  turns, when an account's latest report is at least `limits.claude_pull_after_s` seconds old
  (600 by default, 60 or more), usage asks Claude Code 2.1.353 or later for its plan
  limits. It uses that account's sign-in and sends no prompt or model request. The
  answer carries Claude Code's fetch time. Usage keeps it only if it was fetched no
  more than five minutes before the command started. If turns is absent and
  `limits.pull_claude` is off, Claude's rows say `turns is not installed`.

  Each start rewrites the account's `.claude.json`, may renew its sign-in, and keeps
  one of the five most recent backups. If something asks for the limits all day, the
  backups can all be from the last hour. To stop these reads, turn off "Read idle
  Claude accounts" in Settings or set `limits.pull_claude = false`.
- A harness with a usage-command reader is read by running that harness's own
  usage command (its reader says how often, and the switch that turns it off).
  Before each run the runner checks the program's version, runs the command in
  an empty folder with a 10-second deadline. At the deadline the runner ends Claude
  Code's process tree. For commands without input it ends the process it started.
  A failed read
  keeps the stored readings and says why; `--no-pull` runs no harness's usage
  command.
- **Muse** readings come from `muse usage --json`, run when the newest Muse reading is
  older than `limits.muse_pull_after_s` seconds (600). It needs Muse 1.5.0 or later.
  The weekly window is `7d`; the shorter window has the length Muse gives (`5h`,
  `180m`) or, when Muse gives none, is labelled `window`, and it shows as one row once
  Muse reports it. It is not a room key: a limit rule on Muse names `7d`. Moxi's usage
  read turns Muse's self-update off for that one call (`MUSE_NO_AUTO_UPDATE=1`) and
  takes `META_API_KEY` out of its environment, so it reads the subscription; every other
  Muse run still updates as before. Set `limits.pull_muse = false` to start no `muse`
  process for limits.
- **Antigravity** readings come from `agy usage --json`, run when the newest Antigravity
  reading is older than `limits.antigravity_pull_after_s` seconds (600). It needs agy
  1.5.22 or later. agy gives two groups, each with a weekly and a 5-hour window: the
  Gemini group is Antigravity's main limit (`5h`, `7d`), and the Claude and GPT group
  reads `5h 3p` and `7d 3p`, which a limit rule names the same way. A window agy says
  does not apply now reads `unavailable` with that reason. Moxi's usage read sets
  `AGY_CLI_DISABLE_AUTO_UPDATE=true` to turn agy's self-update off for that one call;
  agy doesn't document that switch, so a later agy may ignore it and update during a
  read, as every other agy run does. The read starts agy in usage's own empty
  `commands/` folder, which agy may list among the folders it has run in. Set
  `limits.pull_antigravity = false` to start no `agy` process for limits.
- **Grok** shows its weekly percent and reset only on the `/usage` screen of its own
  dashboard, so its reader is not a quiet usage command. Once every
  `limits.grok_pull_after_s` seconds (3600, at least 900), usage starts Grok's whole
  interactive dashboard (`grok dashboard`) in the background, off-screen, on a private
  terminal, with Grok's self-update turned off. Usage sets `GROK_FOLDER_TRUST=0` so Grok
  trusts usage's own empty `commands/` folder for that launch alone, without saving a
  trust record. It types `/usage`, reads the weekly percent and reset, closes the window
  and quits Grok. It sends no prompt and starts no session. A Grok that was never signed
  in opens a sign-in page when it starts, so usage starts no Grok process until it finds
  a sign-in: Grok's sign-in file (`auth.json` in
  `GROK_HOME`, else `~/.grok`), or `XAI_API_KEY` or `GROK_CODE_XAI_API_KEY` set. It looks
  only at whether the file is there and never opens it, so a sign-in that has run out
  still counts as one. With none, the row keeps its stored figures and says Grok isn't
  signed in. Usage then runs `grok leader list` and skips the read while any Grok
  background service runs. The read needs Grok 1.0.92 or later, and a pseudo-terminal (on
  Windows, Windows 10 1809 or later). Only the percent and reset are kept; nothing else on
  the screen is stored or logged. A Grok update that redraws the screen can stop the read
  until Moxi is changed, and the row then says why instead of showing a number. To turn it
  off, switch off "Read Grok's limits" on the Settings page, or set
  `limits.pull_grok = false`. Grok's log reader stays on either way.

A window is known by its duration, whatever slot the harness puts it in: `5h`, `7d`, or
its minutes. A per-model weekly cap is its own row (`7d opus`). Each row is `fresh`,
`reset` or `unavailable` with the reason. A direct Claude answer supplies a 5-hour or
7-day row until a session reports that window again. A direct answer supplies no start,
pace or projection. Among Claude session readings, the one with the latest
future reset time, so an idle session's old number never passes for fresh; on a tie the
newest reading, or the highest percent among readings observed within 15 minutes of it,
so a counter cleared before its reset shows its new number. Codex's takes the newest
reading. When a window has three or more
readings of its current period in the last `limits.projection_minutes` (60), a straight
line through them says when it reaches 100%, given only when that comes after now and
before the reset. The line names that basis: `full by 7:40 PM on a straight line over the
last 60 minutes`. Of what else a reading says, the line prints only a spend limit's
dollars; `--json` keeps all of it.

After a window resets, it reads `not reported` when a newer reading of the same harness
and limit no longer names that window. Its last-report time says since when, but does not
make the harness's limits line look older; for room rules it remains a reset window and
counts as 0% used.

A row also says when its window opened (`opened` in `--json` and from Python): the reset
time less the window's duration. It is null when either is unknown, when that time is
not earlier than the first reading of the period, and for a window at 0% with one
reading: a window is not said to have opened at a time it had already been read at, nor
from one reading that shows no use.

A reading's age counts from the last report of its figures. The store keeps that time
on the row (`seen_at`). The same Claude figures reported again leave the row in place
and move that time to the later report. Codex stores each report as its own row, so
the newest one's time is the last report.

usage also offers a Claude status line segment, `moxi_usage.segment`. It reads the
`rate_limits` that Claude Code hands its status line command and shows each window by the
same rules, such as `5h:42% 7d:61%`: green under 50%, yellow from 50%, red from 80%,
`5h:reset` once a window has reset, and a window with no percent left out. A spend
limit shows as `spend_limit:<percent>`, which can pass 100%. It reads no file and records
nothing, so with no `rate_limits` (an API key, or before Claude's first reply) it shows
nothing.

## Room

`room()` says whether a harness has room under a limit rule. You keep the rule. usage
checks its shape.

The optional `plan` key names the harness whose plan readings the rule reads. Without
it, the rule reads the harness whose room was asked for. The answer still names that
entry harness, but its windows, account selection and wording come from `plan`. An
explicit `usage_account` must belong to the plan harness.

For example, an OpenCode rule with `plan = "codex"` reads Codex's `5h` and `7d`
readings. It matches the OpenCode lane's spending only when OpenCode uses the same
ChatGPT account. Another account, an API key or another provider spends a different
limit, and Moxi cannot inspect OpenCode's sign-in.

A mark names a window and either a percent or a pace. A percent mark is over when the
used percent is at or past the mark. A pace mark is over when the used percent is
strictly above its line, `pace` times the fraction of the window already passed, times
100. A window that has reset counts as 0% used, however old the reading, so it is under
either mark. A wrap mark is a percent mark judged by that same test. It sets `wrap` on
the answer when it is over, and the room decision stays with the marks.

`when_unknown` is `wait` or `go`. Left out, it is `wait`. It decides only when a mark
cannot be told. That is a reading older than `limits.max_age_s` (900 seconds) that was
under its mark, a window with no reading in the last `limits.history_days`, or a window
with no percent. A reading at or over its mark, with the reset still ahead, is no room
however old it is.

Before marks are considered, a stored signed-out read at most two hours old has no room,
with reason `signed-out`. An older signed-out read counts as unknown, and an unknown
sign-in changes nothing. Otherwise no marks is room, with
reason `no-rule`. A harness with no reader, or a main window
(`5h` or `7d`) its reader does not give, is no room. The reason is `no-reader`. A window
such as `7d opus` or `60m` is read from the store, and with no reading the answer says
the harness has not reported it in the history it keeps. `windows(harness)` names the
main windows a reader gives. Claude, Codex and Antigravity each give `5h` and `7d`; Muse
and Grok each give `7d`.

The first match decides. A mark that is over means no room, and `room_at` is when that
mark stops being over if only the clock moves. Two marks over take the later `room_at`,
and a tie takes the first mark in the rule. A mark that cannot be told leaves the
reason as its state (`stale`, `unread` or `unavailable`), and room follows
`when_unknown`. Otherwise there is room, and the deciding mark is the one with the least
left under it. A known no beats a window that cannot be told. usage schedules nothing
from `room_at`.

`check_rule(harness, rule)` lists every problem with the rule's shape, then a selected
plan harness with no reader or a main window that reader does not give. It reads no reading.
`rule(rule)` reads the same shape and raises `RuleError` at the first problem. `room()`
checks a rule the same way whether it gets a mapping or a `Rule`.

### A floor of usage points

A rule may also set `min_usage_points_left`, the usage points of a window's 100 that
must be left after the job, and `when_usage_points_unknown` (`wait`, the default, or
`go`):

```toml
marks = [{ window = "5h", percent = 90 }]
min_usage_points_left = 5
when_usage_points_unknown = "wait"
```

`room(harness, rule, work=LABEL)` checks the floor on every plan window of the account.
The job's predicted share is the high size of the work label's profile for that harness
(never another harness's), at the window's conservative rate. The job fits a window when
the usage points left, less that share, stay at or above the floor. A window it doesn't
fit refuses the entry (`usage-points`), and so does a mark that is over; marks still read
the window as it stands and add no share. The answer keeps every window as
`floor_windows` and the deciding one as `floor_window`: points left, predicted share,
what is left after, their labels, and the rate's age when it is the last known one.

An entry with a floor waits while one of these holds on a window the floor applies to,
unless it sets `when_usage_points_unknown = "go"` (reason `usage-points-unknown`; the
marks' `when_unknown` never admits it):

- The reading is stale or missing. A reading that names this window clears it.
- The harness has no profile for the work label: it ended no such job in the last 30
  days. One ended job clears it, from an entry with no floor or with `go`.
- The profile holds a job on a model with no price. The model's price clears it at once,
  from the model table or a `[[model]]` row.
- The profile holds a job with no recorded tokens. It clears when the last such job is
  more than 30 days old; the answer gives the day.

When a current Claude Code answer says there is no 5-hour or weekly window, the floor
counts 100 points left for that window and still subtracts the job's predicted share.
A later Claude Code session report that names the window takes over for that window.

A missing rate holds nothing back. A window whose last two days of readings give no rate
is checked at its last known rate, worked out again from the readings kept
(`limits.history_days`) inside the current plan epoch, and the answer says how old it is.
A window with no rate ever known takes no part in the floor, whatever its reading or the
profile says, and the answer says so; with no other window and no marks the reason is
`no-rate`, with room. That is every Antigravity window, every OpenCode, Pi and Copilot
entry (no usage reader), any account whose plan is incomplete (for Muse and Grok, until a
`[[usage_account]]` row gives the plan), and every window after a plan change until the
new plan's first rate. Its percentage marks still hold the entry.

`moxi usage room` prints the answer. See Commands.

## Notices

The `notice` timer checks configured window marks and resets every five minutes, outside
agent sessions. Turn it on and add one or more rows in `CONFIG/usage/config.toml`:

```toml
[notices]
enabled = true

[[notice]]
harness = "claude"
window = "7d"
kind = "mark"
percent = 95
max_age_s = 21600
to = ["operator"]
interrupt = true
expires = "12h"
copy_to = ["observer"]
copy_text = "{harness} {window} usage reached {percent}%. Told {told}."
```

A `mark` fires once per window period when a current reading is at or past `percent` and
its reset is still ahead. It can fire on its first check. `max_age_s` overrides
`limits.max_age_s` for that row; a missing or older reading fires nothing. A `reset`
row has no `percent`: its first check records the time and fires nothing, then it fires
for the newest period whose reset passed since the previous check, provided the period
was used and its readings establish when it opened. That leaves out unused windows and
Codex's moving zero-percent reset.

An `unscheduled-reset` row tells a window that reset ahead of schedule: two consecutive
readings of one account's window, both filed under it, the earlier at 5% used or more and
the later at 1% or less, seen before the earlier one's reset time. The readings store
records each such reset when the later reading is stored (readings already stored are
never checked), and `moxi usage limits`, its `--json` and the page show the reset of a
window's current period: when it was seen, the percent before and the reset it came ahead
of; when those two times fall on different days in the shown zone, both name their day,
today's as `today 6:52 PM`. The row takes no `percent` and an optional `usage_account`
(without it, every account of the harness); its `text` may use `{account}`, `{window}`,
`{percent}` (used before the reset), `{seen}` and `{reset}`. It fires once for each reset
seen after the row's first check, as long as it was seen within the eight days a firing
is kept. Before telling, the timer reads at once the sign-in of an account with a reset
seen since its last read, so a reading filed under the wrong account, which can look like
a reset, is taken off it with its reset and nobody is told. With no such row nobody is
told.

A fall that stops above 1% is no reset, and no row fires for it. `moxi usage limits` tells
a Claude window's fall of 20 percent points or more between two consecutive readings of
its current period, seen before the earlier one's reset time, under the account's line
(`7d fell to 19% used at 7:01 PM, 68% used before, ahead of its reset at Thu 7:21 PM`),
and its `--json` gives it as the row's `fall`. A fall is left out when a reading of the
15 minutes after it is back within 20 points of the earlier percent, as when one session
lags another's reports.

`to` names comms recipients. `tell_live_agents` adds every live agent holding a session,
`tell_directors` adds comms' policy directors, and `tell_queue_owner` adds comms' queue
owner (`[policy] queue_owner`, the one name set to handle the queue); at least one of the
four is required. A row with `tell_queue_owner` needs a comms with the queue owner route
(moxi-comms 0.3.2 or newer); against an older one its firing is recorded and sent to no
one.
Each recipient is sent separately, so one refusal does not stop the rest. `text` may use
`{harness}`, `{window}`, `{percent}` and `{reset}`. `copy_to`, when set, receives
`copy_text` after every first send has an outcome; it may also use `{told}`, the names
comms reached, and never interrupts. The shipped mark and reset texts are used when the
row leaves either text out.

`interrupt = true` asks to steer the recipient's running turn. Usage sends as a
send-only name, so a notice to an agent on `director` or `nobody` waits for the turn to
end. `moxi doctor usage` names live recipients that comms says the notice cannot steer.
For an agent whose session supports mid-turn delivery, set `steered_by = "anyone"` in
its launch preset to let the notice steer. To accept delivery at the turn's end, remove
`interrupt` from the notice row.

Firings are kept for eight days in `STATE/usage/notices.json`, keyed by the harness,
window, kind, percent and period reset. A firing is written before delivery, then its
comms outcomes are added. A process that stops between those writes leaves a firing with
no outcome and does not send it again. Before each check the timer asks comms' teller to
retry sends it recorded as offline or cache-unread, for up to an hour. Without the
`comms` extra, a firing is still recorded with its text and sent to no one.

`moxi-usage-notice --dry-run` prints comms' delivery check and writes and sends nothing.

## The token index

### Accounts and queued jobs

Accounts come from the core `accounts` list. Once that list has a row for a harness, a
`[[usage_account]]` row is optional and adds only `id` and `plan`. The harness defaults
to Claude when the row omits it. Usage ignores `name`, `home`, `default`, and `harness`
in that row because the core list decides them; `moxi doctor usage` names those keys as
removable. Add and name an account in the core list, then add a usage row only when you
want to configure its tier or window shape.

For a harness that declares a sign-in status command, usage runs that command in each
account's own environment through `moxi.proc.run`. The notice tick reads it at most
hourly; `moxi usage accounts` and `moxi doctor usage` read it on demand. A read has a
15-second deadline and is classed from the UTF-8 JSON it prints, not its exit code: a
boolean false is signed out, true is signed in, and undecodable output, an absent or
unreadable boolean, a missing binary, or a timeout is unknown. One account's failure
never stops the others. A stored signed-out read holds room for at most two hours; older
reads count as unknown. Usage keeps the last two results and the last confirmed tier
change. An account with an existing configured, detected, or confirmed plan closes its
plan epoch only after two agreeing reads on the new tier at least an hour apart; a
changed provider plan id with the same tier closes nothing. The sign-in supplies tier
and provider plan id and keeps the open epoch's windows; configuration supplies windows
when present, otherwise limits readings do. A configured tier that differs is shown but
not used and never rejects job measurements; differing windows still may. Usage's
interface 15 exports read-only `signin_state`, `signin_states` and `SigninResult`, and
`/api/limits` carries `signin_state` on each window row.

Usage also notes who each account's folder is signed in to, where the sign-in command's
answer names the account (Claude's `email`): it keeps only a SHA-256 digest of that name,
never the name, and shows neither. The first signed-in read that names someone sets the
digest. A later read that names another account opens a changed span, from the last read
that matched to the next read that matches. A limits reading observed inside the span, or
an indexed session file whose first request falls inside it, belongs to no account: no
rate, profile, plan epoch or reset record uses it, and nothing moves to another account.
A file is filed whole, so one begun before the span keeps its account, a session resumed
after the change included. A read that names nobody (signed out, failed, or a harness
with no sign-in command) opens and ends no span, and a changed sign-in never supplies a
tier, a provider plan id or a plan epoch. This has three limits. A span is as wide as the
reads around it, so right readings lose their account too: those from up to one read
interval (an hour) before the folder changed, and those from after it was put right until
the next read. They are kept without an account, and rates and resets see a gap there.
And the digest is of whoever the first read names, so a folder already signed in to
another account by then is not seen as changed; when two accounts of one harness have the
same digest, both are named as signed in to one account, which opens no span. And the
name is the email alone, so a change between two organizations that share one email is
never seen.
Readings from before the change was seen are not repaired.

`moxi usage accounts`, `moxi usage limits` and `moxi doctor usage` (as a warning) say a
change, what follows from it, and the ways out with what to type:

- It was a mistake: sign the folder back in with the harness's own command
  (`claude auth login` for Claude, with `CLAUDE_CONFIG_DIR` as that account has it), then
  run `moxi usage accounts`, which reads it at once.
- It is meant to stay: give the folder an account of its own, with an id no account has
  had. While no list has a row for the harness, one command does it, printed with the id
  and name filled in:

      moxi config set moxi accounts --add "{id = 'claude-2', harness = 'claude', name = 'Claude Code 2', home = 'default'}"

  Where the account is listed, change the `id` of its row by hand, in the file
  `moxi config moxi path` names (`moxi config usage path` for a `[[usage_account]]` row
  that is the account), then in its `[[usage_account]]` plan row and in each queue entry whose
  `usage_account` is the old id. Don't add a second row for the same folder: two accounts
  of one harness may not share one, and the whole list is refused.

  The next pass files the folder's older session files under the new id too, those from
  before the change included, so that account's burn can read high until
  `points.burn_hours` have passed. No rate counts them: a rate reads only between the new
  account's own limits readings.

With no row for the harness, the account's folder is the one the harness's own variable
names where the command runs (`CLAUDE_CONFIG_DIR` for Claude), else the default one. The
sign-in is read there, and the printed ways out name that folder. If your shells set that
variable and the timer doesn't, the two read different folders. When those are signed in to
different accounts, each switch reads as a change of account and the figures lose readings
to it, so give both folders a row in the core `accounts` list.

What follows depends on the list. A listed account keeps only its own readings, so a
queue entry with limit marks finds its last one too old after `limits.max_age_s` and has
no room (unless its rule says `when_unknown = "go"`) until that window's reset time, when
the window counts as 0% used again. With no row for the harness, limits and the room
check also read the readings that have no account, so they show and go by the other
sign-in's figures.

Before the core list has a row for a harness, usage keeps reading its old account rows
in full. Such a row gives a stable `id`, display `name`, `harness`, and `home`.
`home = "default"` means the harness's normal home; another absolute or home-relative
path selects that harness home. One row per harness may set `default = true`; a sole row
is the default automatically. Source roots for these rows may not overlap. Usage asks
sessions for an account's transcript root when the harness's home variable selects it.
For a legacy OpenCode, Muse, or Antigravity row with a folder home, that folder itself is
the source root.

The launcher selects an account before a queued run, stamps its id, and brackets the run
with `begin_job` and `finish_job`. usage records the account and plan epoch at the start,
then records the end before indexing and joining the exact source session. The compact
job tables keep normalized token vectors and window boundaries, never prompts,
responses, credentials, environment values, or configured home paths. Repeating either
call is safe. `moxi doctor usage` prints the canonical usage store and warns if the
launcher last observed another one.

A queued run whose launch selects no account (its harness has no row in the core
accounts list, or its preset names a home no account holds) is bracketed too, under the
account whose configured source root is the one its launch's own environment gives
(`observed_account`); when that root is no one account's, the run is not observed. This
only watches: the launch's environment, account and stamps are what they would be
without usage, and a fault in usage's begin or finish call is kept on the run as
`usage_error`. A run whose session the launcher learns is joined to it. A run that learns
none (a headless Grok or Muse run, an Antigravity slot run) is logged with its rotation
entry, work label and outcome and its session unknown, and its tokens stay in the row
usage makes for that unqueued source session.

### Usage points

`moxi usage points` counts each usage account's plan windows in usage points. A usage
point is one percent of one account's window, so every window of every account holds 100.
A usage account is a `[[usage_account]]` row, a row of the core accounts list, or the one
implicit account of a harness with neither.

A window's used points are the provider's used percent, and its left points are 100 less
that, never below 0. Both come from a fresh reading only (state `fresh`, no older than
`limits.max_age_s`); with a stale or missing reading both are unknown. They need no rate,
so they show while a rate still collects, and they are `measured`.

What a job costs on a window is its weighted size times the window's percent per size.
The weighted size of a group of requests is what the cost tracker prices it at
(`moxi usage terms`): fresh input, cache reads, 5-minute and 1-hour cache writes and
output at the exact model's own prices, tiers included. It is worked out at each read and
never stored, so a price update or a `[[model]]` row reweighs old and new requests alike
without starting a new plan epoch. No size, rate or dollar figure is ever shown.

For each account, plan epoch and window, usage sets each climb of the provider's percent
against the account's whole indexed flow over the same half-open interval, queued work
and not. Only a complete interval counts: none of its requests left a token count out,
and every group of them was priced. A rate needs five complete intervals and three
percentage points of movement, and percentages never cross a plan epoch. The typical rate
is all complete movement over all complete size; the conservative one is the highest
(the largest cost and burn, the earliest fill) and the optimistic one the lowest, each
widened by the reading's quantum. A climb with no local flow shows that something
elsewhere spent the plan, and counts only in the pooled rate. When no complete climb has
local flow, the window keeps collecting. When the newest three complete intervals don't
overlap the earlier ones, the window is `changed`: its costs, burn and fill are unknown
while its used and left points stay. A climb with no local flow among those three counts
as above any rate. An incomplete plan or one whose configured and detected facts
disagree has no rate either.

Unknown is never 0. A request that left a token class out makes its group partial: its
reported classes are weighed, and the result is an `estimate` that names the absent
classes. A job none of whose requests reported any class has no recorded tokens, and its
cost is unknown. Where a provider bills a cache write as input, an unknown write count is
priced as the tracker prices it, the rule is named, and the request is not partial.
Tokens of a model the table can't price have an unknown size: a job's cost, a work profile holding
such a job, an interval (left out and counted) and an account's burn are unknown, and the
text names the model once, with the fix: its published price goes into the model table
(`moxi usage prices update`, or a `[[model]]` row in usage's config).

An account whose harness has no usage reader (OpenCode, Pi and Copilot) has no used or
left points,
burn, fill or cost: each is unknown, with the reason `no usage reader`. A window its plan
lacks has no share and decides nothing; its table names the account with `no such window`.
A window that counts only some of its account's models gets a rate only when its source
names them. Antigravity's groups (`gemini`, `3p`) don't, so each shows its used and left
points from its own reading, and its costs, burn and fill are unknown.

Burn is the account's whole indexed flow over the last `points.burn_hours` hours, per hour,
in each window's points, with the three bounds. Fill extends the typical burn to where the
left points run out; a reset before that shows as `resets first`, and a burn that isn't
positive or isn't known gives no fill time, with its reason. The provider's own pace in
percent per hour stays beside it.

The account's one figure, `usage_points_left`, is the least conservative left points of its
windows, with the deciding window named, even when `--window` narrows the rows shown; it
is unknown while any window's left is unknown. Muse chooses its shorter window's length
and can leave it out. Such a window can't be valued: the figure is unknown then, and a
note says so. A limit that isn't a usage window, such as Claude's spend limit, doesn't
count here.

A plan window's `allowance` may name only a documented provider counter's unit. No harness
documents one, so usage refuses its config while a plan window has an `allowance`, naming
the account row and the window, until you remove it.

Every derived number carries its provenance labels: `configured` when a price row of
usage's config priced one of its requests, `estimate` when it is fitted, partial or a
projection (fill time is the only projection), `local-only` when it is what this machine's
index sees of an account or a label (rates, burn and profiles), and `measured`, alone, when
none of those applies. A job's own size is `measured` when complete; in a window's points it
takes the rate's labels too, so every cost and burn is at least `estimate` and `local-only`.

`moxi usage points jobs` gives a work profile per work label and harness: the ended runs of
that label as that harness ran them, on any of its accounts, in the last 30 days, with the
costs of the typical (median), low and high job on every window of every account. The
figures stand only when every job has a size. A job on a model with no price makes them
unknown until a price is added; a job with no recorded tokens makes them unknown until the
last such job is more than 30 days old, and the line gives that date. A run that started no
turn spent nothing and is no job: the stored `outcome` `launch-failed` or `synthetic-error`
leaves it out, unless a model's tokens were recorded for it. A run with no end recorded is
counted beside the figures. JSON keeps every run read, those left out included, with its
token rows by class and exact model, as an audit log.

A run marked `launch-failed` may have begun a turn, and then its spend is missing from the
profile.
`--since` changes the profile and the clearing date that are printed, and never a room
check.
A run cut off in its last prompt can read a little low, since that prompt's tokens may
never have been written.

A run's record can carry a label: a `group`, the piece of work the run was made for, and
a `part`, what the run did in it. Both are short texts another module gives usage
(`begin_job` at the run's start, or `label_run` later, by the run's id, for a run that has
none); usage stores them and reads no meaning into them. A group is opened and closed
(`open_group`, `close_group`), and can be opened again after it closed: a run belongs to
the opening that was open when it started, so the runs of work that was given up and
started again stay apart. `moxi usage points group GROUP` prints each opening, oldest
first: the whole and each part, with the runs counted and not counted and the cost on
each account's window that has a figure.

A run is counted when it has ended and every token class of its requests is known and
priced. An ended run with no recorded tokens, one that left a class out, one on a model
with no price and one with no end recorded are not counted, and the figure of their part
and of the whole then reads `at least`: unknown is never counted as nothing. A run that
started no turn, by the rule for work profiles above, spent nothing and is neither. An
opening is complete only when it closed as finished, at least one of its runs is counted,
none is uncounted or expired, and whoever closed it named no run usage has no record
of (`missing_runs`). The line names any reason the opening is incomplete. A part's
share of the whole is given only when no figure of the opening is a lower bound.

Ended runs are deleted after `points.history_days`. A labelled run that belongs to an
opening still open is kept until that opening closes, so long work is not short of its
early runs when it ends. A labelled run whose group has no open opening is deleted like
any other. Once a run that can affect an opening's usage expires, the remaining sums
for the opening are reported as lower bounds.

A window whose conservative rate is more than three times its optimistic one has no
steady rate yet, and `points group` shows no figure on it: `rate not steady yet`.

#### Usual ranges, guesses and the record

An opening can also carry the repo its work was made in, a guess and a result, each
saved once and never changed. The guess (`save_guess`, or `guess_group`, which opens the
group and saves the repo's ranges as they stand) is the repo's usual ranges when the
work began: the whole and one part, say the building, saved with the label names the
caller says make that part. A part's size is the sum over its names, so a caller whose
building runs carry two labels names both; usage reads no meaning into a label. A guess
is made while the work is open: a first guess on an opening that has closed is refused.
The result (`save_result`, once the opening has closed) is what it was found to have
used: the total and each part, the runs counted and not counted, whether it is complete,
the accounts it ran on, and how many cloud checks its caller sent that left no run
record, which are never in the total. Both are kept in the cost tracker's weighted price
of the runs' requests, the same ruler points are worked out from, so comparing them
needs no rate; that size is never shown. The records stay when the runs they were added
from are deleted.

A repo's usual range (`usual_ranges`) runs from the 10th to the 90th percentile of its
newest 40 openings that closed as finished with a complete result, and is known only
once there are 20. There is no rough guess before then. These are the numbers the
rounds module uses for a project's usual building time, and the two are kept the same.

A complete result with a saved range is judged by size alone: inside its range, above
or below it. An incomplete one is a lower bound: above when that is already over the
range, otherwise not known. A result with no guess, or a guess saved before the repo had
a range, is not judged.

    moxi usage points record REPO [--json]

prints the record of a repo's builds: how many of the newest 40 judged were inside their
range, how many landed builds were left out as incomplete (and how many of those were
already above) or with no guess, then each closed build with how it held and, on each
account it ran on that has a weekly rate, what it used and the range it was given in
points of that account's week, as if all of it had run there. A range's ends are rounded
outward to a tenth, and a low end under a tenth reads `under 0.1`. An account whose
weekly rate is not steady shows no figure. Like every account-wide command it is
refused to an agent at `usage_cli = own` or `off`.

Every request every harness wrote is kept in one SQLite file, `STATE/usage/index.db`, so a
report never reads the harnesses' files itself. A pass brings it up to date: it lists each
lane's sources through sessions and reads only what changed since the last pass, from the
cursor it stored for each source. A file it does not read again still takes its kind,
agent id and, where the listing names a parent (or, for Antigravity, names none), its
parent from the listing, so a row indexed under an older kind follows the listing
without a rebuild and its requests still count the same.

The lanes, in the order a copy of the same request is claimed when two files hold it:

- `claude`: the live Claude Code transcripts, their subagent files and workflow agent files;
- `codex`: the Codex rollouts;
- `opencode`: OpenCode's database, one source, its requests filed under one row per
  session;
- `muse`, `grok`, `antigravity` and `pi`: those harnesses' session files. A Pi fork's file
  copies its parent's requests: each is counted once, and kept apart from the fork's own.
  An Antigravity request is one request of one conversation: two conversations at the
  same step and line both count, and two copies of one conversation's record count once.
  An Antigravity conversation another one names is filed as that one's subagent, under
  its parent, from the listing's parent where its own header names none;
- `copilot`: GitHub Copilot CLI's session files, one a session, which hold the lines of
  every agent of the session, a helper's with its own `agentId`. Each file is read once
  for all its agents, so a helper's tokens are in its session's sums once and the
  reports show them as the helper's. A helper whose parent can't be told from the file
  is counted by usage all the same; memory doesn't index it;
- `cloud`: the stored copies of cloud Claude Code sessions, in the store sessions pulls
  them into (see sessions' README, Cloud sessions). The lane is there while the store's
  folder exists and sessions offers its folder (interface 18); with an older sessions there
  is none. Its files have no account, so a copy's requests are in no account's figures
  (its flow, burn and rates);
- `archive:<id>`: each archive root in the config, in config order: a directory holding a
  `projects/` tree, such as a backup of an older machine's Claude Code files.

The order only ranks one lane against another, with one exception: a request that a
cloud copy holds and a file of another lane holds too is counted by that other file,
whatever the two files' sizes, starts, ranks or the order they were read in. So a cloud
session you also teleported by hand counts once, in the local transcript, under the
account that file belongs to, and a copy that appears later moves no account's figures.
The same goes for a copy and an archive, and for loads, marks and prompts. Every pass gives each archive lane's rows
the rank its config place gives now, an unplugged or held archive's too, so a reorder of
the archive roots, or a new live lane ahead of them, moves every archive at once and two
archives holding the same session never swap.

```toml
[[claude.archive_roots]]
path = "/mnt/backup/old-laptop/.claude"
id = "old-laptop"
```

The index reads these lanes and no other. sessions can also list Claude Code transcripts
in another account's folder (the core `accounts` list; sessions' `claude.account_dirs`
is retired) and in Cowork's folders (its `cowork.enabled`, off by default). The index
does not read those. Their requests are not counted, and no report marks them as missing.

A pass never deletes rows on a listing that came back empty or unreadable. An unplugged
archive drive, an emptied or remounted projects directory, a directory the pass can't
read, or a rollout Codex compressed after a week idle keeps its rows, marked held with the
reason, and they still count. They clear the next time the source is listed and readable.
The cloud lane is the exception: its store is sessions' own, so a listing of it that
comes back empty is an answer, and the rows of a copy that is no longer in the store (one
`cloud.keep_days` removed) go and hold nothing. A listing that failed deletes nothing
there either.
Nor does a pass delete, hold or rewrite rows read from another root. A live lane's root
can move between passes (`CLAUDE_CONFIG_DIR`, `CODEX_HOME` or `XDG_DATA_HOME` set for one
run), so a pass changes only the rows under the root it lists now or read from it, and
for OpenCode the sessions of the database it lists now. The rest keep counting, and
`moxi usage index` names them on the lane's line as `N from another root, left as they
are`. An archive lane's rows are all its own: point its id at a new path and the old
path's rows go, as a gone file's do.
An archive copy of a session that still has a live transcript is not read. A Codex rollout
that Codex imported from elsewhere (its turn ids, or the imports file, say so) is skipped,
so it is not counted twice. A rollout whose only mark is the desktop app's originator is
counted.

Beside its requests, a Claude transcript keeps the prompt ids it wrote, a prompt that drew
no request (`/exit`, `/clear`, another local command) included; the Sessions table's Turns
counts them.

With Moxi's projects module installed, the pass records each session's project key while
its directory exists, so a build worktree's sessions keep their project after the worktree
is removed. A directory that no longer exists is never looked up. A cloud copy's folder
is the checkout sessions places it in, which can change; when a copy's `cwd` changes, its
recorded project key is cleared and looked up again from the new folder. A file of any
other lane keeps its recorded key.

## Reports

    moxi usage daily|monthly|sessions|models|projects [--since DATE] [--until DATE]
        [--harness claude|codex|opencode|muse|grok|antigravity|pi|copilot]
        [--project KEY] [--model MODEL]
        [--utc] [--no-pass] [--json]

Each report runs the token index's pass first, so it counts what the harnesses have
written up to now; `--no-pass` reads the index as it is. A request that sits in several
files (an archive copy, a resumed session, two copies of one Antigravity conversation)
is counted once. Two Antigravity conversations never share a count. A report that counts a
cloud copy says once, after its table, that its figures are a lower bound, with the lines
sessions gives for what each copy lacks (`lower_bound` in `--json`, with the copies'
count); a report with no copy prints as it did. `daily` and `monthly` group by
day or month and model, cut in the shown zone (the time settings' `time.zone`), or UTC
with `--utc`; `sessions` puts a session and its subagents together; `models` shows where
each price came from; `projects` groups by the project each session was recorded under,
or by its directory when none was.
`--since` and `--until` are days (`2026-11-05`, `20261105`, `Nov 5`, `today`, `yesterday`,
`tomorrow`), both included, or times (`2026-11-05T10:00`) in the zone days are cut in.

    moxi usage terms [--by model|day|month|agent] [--session ID] [common flags]
    moxi usage requests SESSION [--agent ID] [common flags]

`terms` prints every term of each cost: for each price group (a model, provider, price
tier, prompt-size bound and price period), the tokens of fresh input, cache read, the two
cache writes and output, the price each paid and the dollars, which add up to the cost. By
model it is a reconciliation table; by day, month or (with `--session`) a session's agents
it gives cost by token class and by price tier. With `--json` its total carries `saving`,
what caching saved over the report: the cache reads at each price group's own input
price (`reads_at_input`), what those reads did cost (`reads_cost`), what the cache writes
cost over the input price (`write_extra`), and `saved`, the first less the other two,
with how many of the input tokens were read from cache (`read_tokens` of
`input_tokens`). It is an estimate: the same tokens with no cache, at the same table's
prices. `saved` is 0 or less where caching cost more than it saved. `saving` is null when
the report holds no cache read, and when a price group that holds cache reads or writes
is unpriced or lacks a price the sums need. `requests` gives one line per request of a
session's agent (`main` unless `--agent` names another): its tokens by class, cost,
context against the model's window, its turn, and a line where a compaction fell. It
exits 1 when no request of that agent is in range.

Cost is worked out when the report runs, from the model table, so a new price or a
`[[model]]` row applies to past requests too, each priced on its own time when the row has
a price period. Tiers apply as the table gives them: a long prompt's price, a priority or
flex service tier, fast mode (each fast tier carries its own cache prices, the model's
caching multipliers over the fast input price as Anthropic's pricing page gives them: Opus
5.5 reads its fast cache at $0.40 a million, 0.05x). A tier that leaves a cache price out
gets the tier's input price times the provider's default multiplier. Two marks keep a total
honest:

- `u`, unpriced: tokens of a model the table cannot price are counted apart and left out
  of the cost, never priced at $0. Add a `[[model]]` row to price them.
- `?`, unknown counts: some request in the row had a token count its harness did not
  report, so the row's sums are at least what they show. Where a provider's rule stands in
  for a missing count (OpenAI bills cache writes as input, and Codex does not report
  them), the rule is named instead.

## Context and the restart point

`moxi usage context SESSION` prints how full a session's context is, from its newest
size: `context 412,330 / 1,000,000 (41%)`. The tokens are the size the harness wrote,
cached tokens included: on most harnesses the newest request's whole prompt, on Grok Build
the size on its newest tool call, which holds that call's output too (Grok writes a
request only when a turn ends, as a sum over the turn, which is no context). The window is
the one the harness wrote on the newest request (Codex does), else the model table's for
the model that request names (on Grok the last finished turn's), and when neither is
known the line says `window unknown`. `--agent ID` reads one of the session's
agents from its own file (a Copilot helper's lines in its session's file), `--harness`
names the harness (else every harness whose sessions usage reads is asked, and a session more than one holds is refused, naming each
harness and where it holds the session). It exits 0 whenever it names the context's
state, `context unknown: <why>` included. A session or agent it cannot find, or a session
in more than one harness, is an error: one line on stderr, nothing on stdout (with
`--json` too), exit 2. It reads
through sessions alone, so it needs no turns.

The restart point is where carrying on with a session costs more than restarting it. It
is Wilson's economic order quantity: a restart costs one cache write of the settled
context, and each call costs a cache read of a context that keeps growing. Each reader
(the main session, and each of its agents) works its own out from its own calls as they
come, so a fresh install has marks from its first session and every reader is warned at
its own point. A reader's calls are the requests on its own chain, in file order:
sidechain, synthetic, and a fork's parent requests are left out of the main session's: a
Claude fork's `forkedFrom` requests and a Pi fork's copied ones, which sessions' Pi reader
marks carried on every read, also one that starts past the copy. The first request the child owns still reports the whole prompt it sent,
including the copied base context, so that request is the fork's starting context. The
calls fall into cycles: a
cycle starts at the first call, and again at a call whose context is under 60% of the
call before (a compaction, or a clear that keeps the session). From them:

- S, the settled context, is the context of the cycle's fourth call, and before it the
  newest call's.
- P, the prefix a fresh start would read from cache, is the cycle's first call's cache
  read when that call read at least a tenth of its context, else half that context; never
  more than S.
- g, the growth a call, blends a starting growth of 1,500 tokens, counted as 10 calls,
  with the differences between the reader's calls (not the one that starts a cycle), so
  the reader's own numbers take over as they come in.
- w, the write cost, is the newest call's model's cache-write price over its input price.
  A model priced for both 5-minute and 1-hour writes (Claude's) weighs the two by the
  1-hour share of the first call that wrote to the cache and said which; one with a single
  write price takes it, and one with none (OpenAI bills writes as input) takes 1.0.
- r, the read cost, is that model's cache-read price over its input price.

The starting growth, its weight and the half are fixed in `thresholds.py`, each with the
measurement it came from; none is a setting. From these, the restart interval is
`N* = sqrt(2W / (rg))` calls, `W = w(S - P) + rP` being what a restart costs, and the
marks sit at `S + gN*` (1x), `S + g(1.5 + sqrt(1.25))N*` (1.5x) and
`S + g(2 + sqrt(3))N*` (2x). The restart point is unavailable, with the reason, when the
model table can't price the model (it doesn't know it, or has no input price or no
cache-read price of the row's own), when no call names a model or states its cache read
(a harness that never says it may not cache at all), or when the numbers give no restart
point. A model with an input price of 0 is priced: OpenCode's free models never get a
`1x`, `1.5x` or `2x` warn-at mark, since restarting a free session saves nothing (a
percent mark, which rests on the window alone, still fires on them; see The warn-at mark).

A model the table can't price still gets marks to fire on, estimated from its reader's own
S, P and g. The ratios r and w come from the model's own row looked up with the request's
provider when that prices it (an exact mark, nothing said), else from the row of the
model's previous version in the table, else from standing ratios, r 0.1 and w 1.25 (the
medians of the shipped table). The previous version is read from the id: the same words
in the same places and a lower version (`claude-opus-5-6` takes `claude-opus-5-5`'s,
`gpt-6.2-luna` takes `gpt-6-luna`'s, `grok-4.8` takes `xai/grok-4.7`'s), the highest one
the table prices with a cache-read price of its own; an id it can't read for certain, or
one with no earlier version, takes the standing ratios. Each place that says an estimated
mark says so, what it rests on and how the real numbers get in:
`estimated from claude-opus-5-5; for the real numbers run moxi usage prices update`, or
`estimated from standing ratios; ...`. When the fetched price table is from today or
yesterday and still lacks the model, the second half names the `[[model]]` row to add
(`id`, `input`, `output`, `cache_read` and `window`) and the config file to add it to.
With `prices.fetch_unknown` on and the launcher installed, both halves add `; Moxi also
fetches the price table once a day`. Once a row for the model is in the table, the next
reading gives its exact mark and says nothing more. An estimate needs calls that state their cache read; with none, there is
no mark.

`moxi usage restart-point SESSION` prints a session's restart point, or with `--agent ID`
one of its agents': its context, call and cycle, its own numbers, the restart interval and
each mark. For a model the table can't price it says `no restart point` and why: it shows
no estimate. It finds the session as `context` does, with the same flags, refusals and
exit codes, and `--json` gives the same as one object. Without SESSION it prints how a restart
point is worked out and the starting growth. Nothing is measured over past sessions, and
nothing is written.

## The warn-at mark

With turns installed, usage's after-tool listener tells the model when a context passes
its mark: `context 120k: past the 1x mark for <model>` (the context in thousands,
halves up). The
mark is the launch's `MOXI_USAGE_WARN_AT` (`1x`, `1.5x`, `2x`, a percent such as `30%`,
or `off`); a session with no stamp gets no notice, and no config setting stands in for
one, and a stamp that names no mark (`3x`, `95%`) is off too. The launcher stamps its
`warn_at` row, `2x` unless the launch sets another; a seat launch or a Codex launch is
stamped only with a mark it sets, so set `warn_at` on such a launch, its preset or
`[defaults]` to be warned. The main session and each of its agents are measured against
their own context and their own restart point, worked out afresh as their calls come in
(see "Context and the restart point"); an agent's line also reaches its parent at the parent's next tool
call. Each threshold is capped at 90% of the context window the session reports, or the
model table's window when the session reports none. If the calls do not give a restart
point yet, a hard mark uses that window bound while the warn mark stays unavailable. A
reader with neither a restart point (nor an estimate) nor a known window has no mark.

A percent mark, `<n>%` with n a whole number from 1 to 90 written plainly (`30%`, never
`030%`, `30.0%` or `30 %`), sits at that share of the context window `moxi usage
context` measures the session against, so `30%` fires once that command's percent
reaches 30: `context 300k: past the 30% mark for <model>`. The window is the one the
harness reported, else the model table's row for the model id as the request names it, so
a `[1m]` id goes by its 1,000,000-token window, while the restart-point marks keep the
base id's window for their cap. It needs no price and no restart point, so it also fires
on a free model and on calls that state no cache read, and no 90% cap applies to it. A
percent mark holds for the main session only, as notice and as crossing; an agent of a
session stamped with a percent notice is warned at its own `2x` instead, and the session's
marks still show the percent. When neither the harness nor the model's own row gives a
window, the percent goes by the window of the model's previous version, else by an
assumed 200,000 tokens, and the line says it is an estimate: `(estimated from
claude-opus-5-5; for the real numbers run moxi usage prices update)`, or `(estimated from
an assumed 200,000-token window; ...)`. `moxi usage marks SESSION` shows the same words.
A percent mark brings no early line of its own (below); the notice's words say it.

The safety limit on context is one machine setting, `marks.safety_limit_percent`, a whole
percent from 1 to 80, 0 (the default) for no limit; `moxi config set` and `moxi config
check` refuse any other value. The listener doesn't read the setting itself but the stamp
`MOXI_USAGE_SAFETY_AT=<n>%` in the session's environment, so a session without the stamp
gets nothing and a change reaches a running session at its next relaunch. The launcher
stamps it on every launch, of any harness and whatever its `warn_at`, and its watch
tells whoever leads the session 10 points later (the launcher's README, "The watch").
Past n% of its
window, measured as a percent mark is, a stamped main session is told once per rise:
`context 121k (60% of 200,000): past this machine's safety limit of 60%.` and what to do,
by the launch's own stamps: a queued run
writes its hand-off file and ends, a launch that may relaunch itself writes its handoff
and relaunches, any other writes a handoff and ends. A borrowed or assumed window's words
follow in brackets. The launch's own notice and the safety speak once between them when
their thresholds are less than 10 points of the window apart: whichever comes first gives
the one line, with the hand-off sentence (`context 110k: past the 55% mark for <model>,
near this machine's safety limit of 60%. ...`), and they arm again together, below the
lower of the two. Both reached on one reading give the safety's line. The session's marks
file keeps `safety_armed_at`, the UTC time the safety was last armed, from the session's
first tool call on: a compaction below the threshold, however shallow, starts a new rise.
A subagent is never counted. `session_safety` reads the same file from outside the session
and writes nothing. The limit only warns: nothing is stopped, cleared or compacted.

On a model the table can't price, the notice, the crossing and an agent's notice fire at
the estimated mark (see "Context and the restart point"), and the line says so:
`context 215k: past the 2x mark for claude-opus-5-6 (estimated from claude-opus-5-5; for
the real numbers run moxi usage prices update)`; an agent's line to its parent carries
the same. An estimated mark is capped at 90% of the reported window, else the model's own
row's, else the previous version's; with none of them, the notice and the crossing are
capped at 90% of an assumed 200,000 tokens, so they come by 180,000. `moxi usage marks
SESSION` shows the words after an estimated threshold, and `--json` gives them as
`estimated` on that purpose. A mark fires once per
rise past it: after a compaction brings the context below it,
the next rise past it warns again. A floor tells turns the context below which the main session's calls
have nothing for usage to do, so they skip the listener. It sits halfway from S to the
lowest armed mark, which a run of skipped calls can't bring the mark under until it has
nearly stopped growing; it is 0 (every call runs the listener) while the session is
catching up on a long file, before its cycle's fourth call, and from a compaction or a
clear until the next read after it. The mark reads Claude Code,
Codex and OpenCode sessions alike, and a Codex or OpenCode subagent's own record. On
OpenCode, turns' plugin adds the after-tool text to the tool's output on OpenCode 1 runs
of turns' OpenCode host, so the model reads the line there; OpenCode 2 has the plugin
register only its before-call hook, so there no after-tool text reaches the model.

A session whose marks are estimated is told so early, in one line, at the first tool call
the listener reads it at (a call that catches up on a long record leaves it to the next):
`context marks for claude-opus-5-6 are estimated from claude-opus-5-5; for the real
numbers run moxi usage prices update. They are capped at 90% of its 1,000,000-token
window.` With no window known it says `of an assumed 200,000-token window, the stop mark
aside`, and with a fetched price table of today or yesterday the `[[model]]` row to add,
as the notice does. It comes once per session and model (by its base id, so a dated or
`[1m]` id is the same model): a second model gets a line of its own, and a model whose
marks are exact gets none. An agent's model is told to the main session, at its next
tool call or prompt, and only where the launch stamped a notice mark, since an agent is
read only then; the main session is told under any of the notice, crossing or stop
stamps. The line waits with the other waiting lines, so it comes after a notice that
fires on the same call, and the waiting lines' cap and deadline hold for it. An endpoint
that starts again within the session says nothing again, since the session's marks file
keeps the models told; a session resumed after its endpoint ended (which deletes that
file) is told once more.

A launcher that recycles at a limit stamps `MOXI_USAGE_CROSSING_AT`; each rise of the
main session past that mark calls every handler registered on the entry-point group
`moxi.usage.crossings` with a `Crossing(harness, session_id, mark, tokens, threshold,
model, at, *, is_reminder=False)`. Handlers run one after another, each waited on for at
most `marks.handler_wait_ms` (200). A line a handler returns on the call that also fired the
notice is appended to it after `. `, so the model sees one line; on a call with no notice
it is a line of its own. Each rise fires the crossing again: a reading below its mark arms
it once more, so a launch told at its mark is told again at every rise. usage itself
does nothing on a crossing. The wait is per handler, and turns bounds the whole listener
call by its own `after_tool.wait_ms` (300). A handler should return at once and start any
slow work on its own.

A main session told to hand off while its subagents run waits for them, and can forget
once they are done. So while the crossing stands, each end of one of the main session's
subagents asks the handlers again with a reminder: a `Crossing` with `is_reminder` true
(keyword-only, false on the first ask) and every other field the crossing's own, its
`mark` and `at` included. A handler that knows nothing of reminders sees a crossing it
already answered; one that gives its line once for each rise, as the launcher's does,
answers nothing. usage gives no line of its own. A reminder is asked unless a line of the
crossing already went out and nothing since shows that the main session made a new
request: a tool call, a turn's end (a `turn` row, whatever the outcome), a prompt that
opens a turn, or a request in the record stamped after the line. When usage can't tell,
it asks: a doubled line is harmless, a lost one is not. An end is a background subagent's
task notice, read from the prompt Claude Code submits, or the end of a foreground `Agent`
(or `Task`) call, also one that failed. A background shell, a background start, a
subagent's own events and a helper a plugin started (marked `pluginSteered` and started
by a `toolu_plugin_` call) bring none; when the main session's subagents can't be listed,
an end counts. Two ends in one step mid-turn bring one ask; two prompts that each open a
turn bring one each, also when they were queued before one turn. An end on the call that
fired the crossing, or while its first line is still owed, brings none: that line serves
it. A prompt that tells an end reads the record first, so a crossing the turn's last
request passed is seen there and its first line is asked there. A reminder is asked as a
later try is: after a compaction it waits for a reading, and is dropped if the session is
then under the mark. It is kept in the session's marks file while it is owed, as the
first ask is; a marks file without one is as before, and `as_dict()` names
`is_reminder` only when it is true. When the last line went out is kept in memory only,
so a replaced endpoint asks at the next end. To see the ends, usage's after-tool row names
the tools `Agent` and `Task` (turns' `tools` option): turns then sends usage the input and
result of every `Agent` and `Task` call, up to 4 MiB, in every Claude Code session, which
changes no mark and no stop.

A handler's line comes once for each rise, also when the first ask goes wrong. One that
answers after its wait has its line kept, and the next tool call gives it. One that raises
is asked again with the same crossing on the next tool call, three times in all, each
inside the same wait; then one log line says the line is lost and why. One that answers
nothing is not asked again. A prompt that comes before the next tool call asks and gives
the same way, and gives the other waiting lines too. All of it ends when the context falls
back below the mark: a line still waiting is dropped, with a log line, and the next rise
asks again. After a compaction or a clear, a kept line waits for the first reading past
it, which says whether the session is still past the mark.

A line counts as said only once it is back in turns' hands inside that bound. turns hands
the listener the bound's end, and with less than 50 ms of it left the listener answers
nothing: the notice stays armed and is said on the next call, and lines that are waiting
(an agent's line for its parent, the handlers' lines, the stop text) wait on. A crossing
still counts once its handlers have run, and a stop once its latch is written, so neither
acts twice; only their lines wait. With a turns too old to hand the bound's end, every
answer counts as in time. One gap is left: an answer that usage judged in time and turns
lets go of before it arrives (saving the mark took the last 50 ms, say) is lost, its
notice and lines with it, and only turns' log says the listener was late.

Fired marks and waiting lines are kept in `STATE/usage/marks/`, so a restarted endpoint
doesn't say a mark twice or lose a line; a session's file goes when its endpoint ends. An
endpoint that dies while a handler is being asked has the new one ask again. A handler that
gives its line once for each rise, as the launcher's does, answers nothing then if it had
already recorded the line as given, and the line is lost; the launcher's log says so. At
most 4,000 characters of waiting lines are kept, the newest; when older ones are dropped,
the answer that sends the rest starts with a line saying how many. `moxi usage marks SESSION` prints a
session's marks, thresholds and states; `moxi usage marks` lists the fired marks on disk.

## The stop

A launch can also set a stop mark past its warn-at mark (the launcher's `stop_at`). It is
a multiple `<k>x`, k a decimal of at most two places and at least 1, such as `2.5x` or
`3x`, on the same equation as the named marks: the mark `<k>x` is where the read cost per
call has grown to k times the least it can be, so `1x`, `1.5x` and `2x` are the multiples
1, 1.5 and 2. The launcher stamps it as `MOXI_USAGE_STOP_AT`. A self-relaunch stop carries
the launch's handoff folder as `MOXI_USAGE_STOP_HANDOFFS`. A queue stop instead carries
`MOXI_USAGE_STOP_WAY_OUT=queue` and its exact run hand-off file as
`MOXI_USAGE_STOP_HANDOFF`; usage takes that file's parent as the sole hand-off root.
Either carries, for a run whose launch names one, its round folder as
`MOXI_USAGE_STOP_ROOT`.

The first time the main session's context is at or above the stop mark, the stop fires:
usage writes a latch, `STATE/usage/stop/<harness>-<session>.json`, and tells the model in
one line (`stop.deny_text`). On a model the table can't price the stop mark is an
estimate (see "Context and the restart point"), capped at 90% of a known window but never
by the assumed one, so a refusal doesn't rest on a guessed size. The line then ends with a
sentence that says so, such as `The mark for claude-opus-5-6 is estimated from
claude-opus-5-5; for the real numbers run moxi usage prices update.`, and the latch keeps
what the mark rested on, so every later refusal, in a restarted endpoint too, says the
same. Once the table prices the model, a refusal says only what the mark rested on; the
stop stays latched. The stop never re-arms: a compaction leaves it latched, the
latch outlives the endpoint so a resumed session stays stopped, and the doctor's `marks`
row deletes latches older than `marks.max_age_days`. Before it judges each Claude call,
the guard also reads what the session record gained since the previous call. It latches
on a request at the hard mark or a compaction recorded after the warn mark, so the next
call is held even when the after-tool listener did not run.

A launch can also turn on the commit switch, stamped `MOXI_USAGE_STOP_AT_COMMIT=1` (the
launcher's `stop_at_commit`, off by default). The stop then latches at the run's first
commit after its warn mark, so the slice in hand is finished and committed and no new one
starts. The hard mark is decided first, from the record, and once it is passed no git is
started. Else the guard reads the worktree's `HEAD` before the call runs (`git rev-parse` in
the folder the call runs in, ended 0.4 seconds after the check began) and keeps it by the
call's id. The crossing
request is the first request the record shows at or past the warn mark. Each git
directory has its own baseline: its first `HEAD` read before a call that request, or a
later one, made. The first call that finds `HEAD` moved from its git directory's baseline
latches. So a commit made by a call of the crossing request latches at the next call,
even when the record shows that request a call late, and a later commit at the call after
it. A `HEAD` that can't be read latches nothing and leaves the baselines as they are; the
next call reads it again. A call in another repository, even the
crossing request's first, doesn't hide a later commit in the worktree, but it gives that
repository a baseline of its own. So a commit there latches too, whoever made it: when two
calls past the warn mark run in the same other repository (the main checkout, a notes
repository) and its `HEAD` moves between them, the second call latches, even when the
commit was a lander's or another agent's. With no warn mark stamped the switch does
nothing. The reads and the baselines are kept beside the latch, in
`STATE/usage/stop/<harness>-<session_id>.heads`, so they hold when a call is judged by a
process of its own and when a session is resumed; the doctor's `marks` row deletes the
file with the old latches. Where it can't be read or written, or another process holds its
lock for longer than a part of the check's time, the switch goes on in memory. The file
names the stop mark its baselines were read at: a session resumed with the same mark keeps
them, and one resumed with another mark fixes its own once it is past that mark.

From then on usage's guard `usage.stop` refuses every tool call of the main session
except the wrap-up: git's fixed status, diff and read forms; `git add -A`, `git add -u`
or `git add [--] <path>...`; and a new `git commit` with `-a`/`--all`,
`-i`/`--include` or `-o`/`--only`, at least one `-m`/`--message`, and an optional
`-- <path>...` tail. The repository and every path must stay in its working directory,
and history-rewriting forms such as `--amend` are refused;
writing, editing and reading (with a `limit`) `.md` files under the handoff folder and
under the round folder (when it names an existing folder), and Codex's `apply_patch` of
such files (on OpenCode, its `write`, `edit` and `read` with `filePath` or `path`, its
`bash` with `command` and `workdir`, and its `apply_patch` with `patchText`; comms' tools
by OpenCode's names, `comms_send` and the rest);
`moxi repo rules`; comms' tools and `moxi comms send`, `reply`, `agents`, `whoami`,
`history` and `remove` on the shell, written bare or as the exact comms command comms
stamped for the session (`MOXI_COMMS_COMMAND`, read from the guard's own environment and
compared as text, in the session shell's own form: `/path/moxi comms send ...`,
`& 'C:\...\moxi.exe' comms send ...`), with no `cd ... &&` and no second command; a
`moxi` by any other path is refused; a `.json` words file for `moxi comms send
--message-file` written with `Write` under the handoff or round folder, and on Codex
added by `apply_patch` (no other file type, no `Edit` of one, and nothing in the project
folders); a new `.json` words file, written the same ways, directly in the folder comms
names for the session's message files (`moxi comms send --help` prints it), and nothing
else there: no other file type, no `Edit` or `Read`, no file that is there already, no
link and no folder below (with no comms, with one that names no such folder, or in a
session whose message files go in its working folder, a words file goes only under the
handoff or round folder); `moxi launcher handoff dir`;
`moxi launcher relaunch --self --handoff FILE` with FILE a `.md` file under the handoff
folder; and Claude's `Skill` and `ToolSearch`, which load a skill (the handoff skill) or a
held-back tool (comms' own) and act on nothing themselves. A tool `ToolSearch` loads is
judged when it is called. A skill that runs forked in a subagent (`context: fork` in its
frontmatter) would act where the stop doesn't reach, so `Skill` loads only a skill whose
file the guard finds (under Claude's folder, the project's `.claude` folders up to the
repository's root, or the skills synced from the account) and none of whose files
forks; any other, Claude Code's own bundled skills among them, is refused. A plugin's
skill, `<plugin>:<name>`, is looked for only in the plugin's installed copies, as Claude
Code lists them, never among other skills of the same bare name, and is refused when
the plugin isn't found.

`stop.allow_commands` (none by default) lists more commands a stopped session may run,
each as a whole command's words, in the worker ceiling's word lists: `<handoff>` stands
for a `.md` file under the handoff or round folder, any other `<...>` word for one name
word, and `<work-paths>` for one or more paths, each under the folder the command runs in
and none starting with `-`. A command with a word more or fewer is refused, so a listed
test command's `timeout` words bound every run of it:

```toml
[stop]
allow_commands = [
  ["timeout", "-s", "INT", "-k", "30", "170", "uv", "run", "pytest", "<work-paths>"],
  ["moxi", "rounds", "check"],
]
```

A refusal gives `stop.deny_text`, its `{mark}` and `{folder}` filled in, the sentence
on an estimated mark, and the reason in brackets. The guard runs only in a session whose launch set a stop mark, on Claude
and on Codex (its shell calls, `apply_patch`, and comms' tools by their `mcp__comms__`
names; Codex has no `Skill` or `ToolSearch`); a subagent's calls are not stopped, since
only the main session's calls grow the context the stop measures.

Two reads serve a caller outside the session, such as a queue that ends a stopped run
once it stops handing in. `hand_in` reads a run's record for its hand-in steps: each call
the stop would let it make once stopped (a write of its notes or a words file, a git
form, a comms call, a
listed command), judged with the run's own stamps and `stop.allow_commands`, with its
start, its end once the record holds its result, and its own limit when its words name
one (a `timeout` duration, `moxi rounds check`'s `--timeout-s`, else 3600 s for the
check). A `Read` and a refused call are no step. A call runs in the folder the caller
names, else the one its record gives: a Claude line's own, on Codex the newest
`session_meta` or `turn_context` line's before it. On a harness whose tool names usage
doesn't know, in a record with no tool calls, one none of whose calls it knows by name,
one with any code-mode `exec` call on Codex (the calls its script makes are not recorded
one by one), or one with a call that has no folder to run in, it answers that it can't
see.
`stop_state` says whether a run has passed its stop mark: its latch is written, or its
record holds a request at or past its warn-at mark in tokens at its own restart point.

A queue stop keeps the same git, Markdown hand-off, comms and listed-command wrap-up,
its hand-off folder being its hand-off file's, but its words tell the model to return for
the queue's next run. It permits neither `moxi
launcher handoff dir` nor `moxi launcher relaunch --self`; the queue already supplied
the exact hand-off file and owns the way out. The self-relaunch mode and its configurable
words are unchanged.

When the stop can't check a call, its judge raises, and turns runs the call. The session
reads nothing about it: usage's guards file names the stop in `LOG_ONLY_BREAKS`, so the
reason goes to turns' log and to `moxi doctor turns`, which clears it once the stop checks
a call again. (A turns older than this tells the model in one line.) A check that turns'
plugin in Claude Code can't send, or gets no answer to in time, is only in Claude Code's
debug log. The judge raises when the
session's record isn't found or doesn't read, when a mark can't be worked out (no price
and no estimate, a price row that gives none, a request that doesn't say its input
tokens), when a latch that is there can't be read, and on any other fault; the log says
so once per kind and process. A fault that lasts lasts all session, so every call runs
unchecked. A latch
already written keeps refusing with the record gone or usage's config unreadable (in its
shipped words), and a session that passed its mark is refused even when its latch can't
be written. A session whose launch set no stop mark, one not past its mark, a record
with no request yet and the wrap-up calls are let through as before.

## The worker ceiling

With turns installed, usage offers turns a guard, `usage.ceiling`, that stops a subagent
whose context has grown too far since its first model call. It is off until you turn it on,
with `ceiling.enabled` (an install leaves it off and lists it) or by adding `usage.ceiling`
to turns' `guards.run`, and it acts only when `ceiling.warn_tokens` and `ceiling.hard_tokens` are both above 0
(both start at 0):

    moxi config set usage ceiling.enabled true
    moxi config set usage ceiling.warn_tokens 250000
    moxi config set usage ceiling.hard_tokens 300000

Past `warn_tokens` of growth the agent is told once, in one added line
(`ceiling.warning_text`). Past `hard_tokens` the agent is latched: its tools are refused
(`ceiling.deny_text`) until it returns, and this holds after a compaction. The warning
says to finish the smallest safe unit, commit it and return; the refusal gives the wrap-up
recipe (commit with one `-m` in single quotes, with no heredoc, `$` or backtick; the commit
line from `moxi repo rules`; every trailer in the last paragraph) and asks for a
`CEILING HANDOFF` block: done, the commit or what is uncommitted, the report's path, what
is left and the next first action. A latched agent
may still call the return tools (`ceiling.return_tools`, `StructuredOutput`), write, edit
and read `.md` files under `ceiling.handoff_roots`, run git's status, diff, add and commit
forms in its working directory or under `ceiling.work_roots`, and run the commands whose
words are, whole, an entry of `ceiling.allow_commands`, such as `[["make", "handoff"]]`.
The word `<handoff>` stands for the path of a `.md` file under `ceiling.handoff_roots`,
held to the same rule as a hand-off file. Any other word written `<...>` stands for one
name word (a letter or digit, then letters, digits, `.`, `_` and `-`):
`[["moxi", "repo", "rules"], ["make", "trailers", "<key>"]]` allows `moxi repo rules` with
no argument and `make trailers` with one key, and refuses either with a word more or
fewer.
Both root lists start empty, and the one command allowed beyond git is `moxi repo rules`,
which the refusal names.

`[[ceiling.scopes]]` rows give selected agents live marks without changing the default
token-growth rule. Each row has a distinct `name`, a `match` regular expression searched
from the start of each line in the agent's first prompt, `warn_at` and `stop_at` as
restart-point multiples such as `1x` and `1.5x`, its own `allow_commands`, and
`stop_at_commit` (default false), which latches the agent at its first commit after its
`warn_at`, read from its own record as the stop reads a run's, with the `HEAD` reads kept
in `heads` beside the agent's markers. There too the record is read first, and a git that
gives no answer is ended 1.6 seconds after the check began. An agent latched at a commit
stays latched, whatever folder its later calls run in and whatever `HEAD` is then, and no
git is started for it; `heads` keeps that latch, which holds until the row's `warn_at`
changes. A matching
agent uses those marks from its own calls, capped at 90% of its reported or model-table
window. On a model the table can't price both marks are estimates, as the stop's are,
and the warning and each refusal end with the sentence that says so. Every unmatched agent keeps `ceiling.warn_tokens` and `ceiling.hard_tokens`.
If `match` captures a group named `root`, an existing absolute folder in that group is an
extra hand-off root for the agent. The list starts empty, so existing installations keep
the fixed token rule. A Grok agent always keeps them (below).
Markers live in `STATE/usage/ceiling/<session>/<agent>/`; `moxi usage marks` lists the
agents past the ceiling. The guard covers Claude and Codex subagents, but a Codex child's
own prompt is encrypted, so it cannot match a scope and falls under the default fixed-token
rule. On OpenCode the guard runs through turns' plugin for each call of a child session,
and reads OpenCode's own tools as the stop does (below). On Antigravity it covers each
call of a subagent, the child conversation sessions lists for it, and reads
`run_command` as the shell tool (its `command`, else its `CommandLine`) and `write_file`
and `edit_file` as the hand-off writes (their `file_path`, else their `Path`); a call whose
two fields differ is refused. Antigravity's `read_file` is not read as a hand-off read, so a
latched Antigravity agent can't read its hand-off file back.

On Muse Code the guard covers each call of a subagent over turns' ACP host: the child its
session's `child_session_bound` line names, its context the input of its newest model
call, cached tokens included. A latched Muse agent's `bash` is the shell tool (its
`command`, and its `workdir`, held to the same directory rule), and `write_file` and
`edit_file` are the hand-off writes, by their `path`. `read_file` is refused, as on
Antigravity, and so is `powershell`, since the guard reads shell text as `sh`: on Windows a
latched Muse agent can write its hand-off file but can't commit. A `muse` typed in a
terminal isn't covered: turns places no hook in Muse's own folder.

On Grok Build the guard covers each call of a subagent, over turns' ACP host and through
turns' hook in Grok's own folder. A Grok subagent is a session of its own, and the guard
reads the record of that session, by the subagent's id, whichever way the call came in;
one whose record isn't found is a failed check. Its context is the size Grok writes on
each tool call (`totalTokens`), input with cached tokens plus that call's output, so both
the current size and the first hold an output, and the growth is off by the difference of
the two outputs. The sum Grok writes when a turn ends is never read as a context. A latched
Grok agent's `run_terminal_command` and `Shell` are the shell tool, judged by its working
directory alone, and `write` and `search_replace` are the hand-off writes, by their
`file_path`; Grok has no hand-off read here. On Grok `ceiling.scopes` don't apply, since a
scope's marks are worked out from priced requests and Grok writes none while a turn runs:
a Grok agent is judged by `ceiling.warn_tokens` and `ceiling.hard_tokens`, and with either
at 0 one whose first prompt matches a scope is a failed check ("scopes can't be worked out
on Grok while a turn runs"). turns' hook in Grok's folder names the ceiling, which takes
every Grok tool, only when the hook is written with the ceiling on: after turning it on,
run `moxi install turns` once; until then `moxi doctor turns` names `usage.ceiling` as a
guard the hook leaves out. Over ACP a Grok agent reads the warning right after the call that
crossed the mark, since Grok drops text added before one. On OpenCode, Antigravity, Muse and Grok, a tool of the
harness's own spelled as one of the allowlist's (`Bash`, `Write`, `Edit`, `Read`,
`apply_patch`) is refused as `<harness>'s <name>`.

The ceiling doesn't cover Pi, where it can't read a subagent's own size while the
subagent runs, or GitHub Copilot CLI. A Copilot helper's size can be read while it runs,
from the usage lines its session's file holds with its `agentId`, but that has been seen
only with a stand-in model, so the ceiling doesn't cover Copilot until a run on a
signed-in account has shown the size too. On both, turns' launch line and `moxi doctor
turns` say it covers no call there. Once Copilot is covered, a Copilot helper is stopped
up to one model call later than on the other harnesses, since the line with a call's
size reaches the disk shortly after the call's check, and the guard doesn't wait for
it; a latched helper's `Bash` is the shell tool, by its `command`, and `Write`, `Edit`
and `Read` are the hand-off writes and read, by their `path`.

On Codex the same rules hold for its shell tool, and its file tool, `apply_patch`, is
allowed when the patch only adds or updates `.md` files under `ceiling.handoff_roots`; a
patch that deletes or moves a file, or that doesn't read as a patch, is refused. Codex
has no tool that reads a file on its own, so a latched Codex agent can add a new hand-off
file, but can update one only from what it still holds in its context. A patch's relative
paths are read from the agent's working directory, as Codex applies them.

One gap remains on Codex. Its shell tool can be told to run in another directory
(`workdir`), but Codex doesn't pass that directory to the guard, so the guard judges a
Codex shell call by the agent's working directory alone. A latched Codex agent can
therefore run the fixed git reads, path-form add and non-rewriting commit forms in a
repository outside its working directory and `ceiling.work_roots`. It still can't amend,
push or run another command that way. If a later Codex passes the directory, the guard
holds it to the same rule.

When the ceiling can't check a subagent's call, its judge raises, and turns runs the call.
The agent reads nothing about it: usage's guards file names the ceiling in
`LOG_ONLY_BREAKS`, so the reason goes to turns' log and to `moxi doctor turns`. (A turns
older than this tells the model in one line.) As with the stop, a check that turns' plugin
in Claude Code can't send, or gets no answer to in time, is only in Claude Code's debug
log. The judge raises when usage's
config doesn't read, when the session's or the agent's record can't be found or read, or a
size it should give isn't there (a Grok record with tool calls and no size on any),
when a Grok agent a scope matches has a fixed mark at 0, when a scope's mark can't be worked out (no price and no estimate, a price row that gives
none or doesn't read), when a hard marker that is there can't be read, and on any other
fault; the log says so once per kind and process. A fault that lasts lasts all session,
so every one of the agent's calls runs unchecked. An agent already refused stays
refused when its record can't be read: this process's memory shows it, or the marker of
`ceiling.hard_tokens` on disk. A scope's marker is named by a mark that only the record
gives, so a new process refuses by it once the record reads. An agent the record shows past
its hard mark is refused even when its marker can't be read or written. The ceiling off,
both marks at 0, a return tool, the main session's own calls, an agent below its marks,
a new agent whose record isn't written yet, and an agent that has made no model call yet
are let through as before: on Claude Code an agent counts as not written yet when the
session's list of subagents reads whole, the agent isn't on it, this process hasn't read
the agent before and no marker of it is on disk. On Grok no agent counts as not written
yet: Grok writes a call's size before the call is checked.

The guard waits up to 2 seconds for a check. With `ceiling.scopes` a new process reads the
agent's whole record, which takes about that long at 80 MB; past the limit the call runs
unchecked, with the reason in turns' log. Without scopes only the end of the record is read, whatever its
size.

## Settings

| Key | Default | What reads it |
|---|---:|---|
| `limits.max_age_s` | `900` | How long a reading stays current for room, and for a notice row without `max_age_s` |
| `notices.enabled` | `false` | Whether the core installs and runs the five-minute `notice` timer |
| `prices.fetch_unknown` | `false` | Whether the launcher's watch has usage fetch the price table for a model it lacks, at most once a day per model |
| `notice` | `[]` | The `[[notice]]` rows described above, and the notices doctor row |

## Skill loads

    moxi usage skills [--utc] [--no-pass] [--json]

`skills` prints each skill name loaded in the last 30 days, today included, most loaded
first: its loads, the sessions that loaded it and its last load. Then, when the count did
not read every transcript in the window, a line for each thing it did not read. It runs
the pass first, waits for another pass up to `index.wait_s` and exits 75 past it;
`--no-pass` reads the index as it is. `--json` prints the answer as one object: `{tz,
days, rows, sessions, harnesses, complete, missing, last_pass}` (also `api.report("skills")`).

**What a load is.** A load is one of a harness's skill mechanisms firing for one skill:
Claude Code's `Skill` tool, a typed `/NAME` and a subagent's preloaded skill; Codex
injecting a skill the user named, its model reading a skill file that Codex's own skill
list names, and `skills.read`; OpenCode's `skill` tool. sessions reads each one from the
harness's own records (sessions' `skill_load` records), and the pass keeps them in the
index beside the requests. A load the harness marks failed is not counted. A model that
opens a skill's `SKILL.md` by its path, outside every skill mechanism, through a file or
shell tool, is not a load in any harness.

One consequence: Codex records a read that uses a listed skill the same way as a read that
reviews it. So a Codex agent that opens a listed `SKILL.md` to review it counts as a load,
while the same review in Claude Code or OpenCode does not.

**Counted once.** A load whose record a harness writes more than once (a branch, a forked
or teleported session, a fork subagent, an archive copy, a turn written again in the same
file) keeps the harness's own id for it, and the index counts that id once, as it counts
a request once. A copy the harness marks (a Claude Code branch) is never the one counted.
A copy no harness marks (a Claude Code forked resume or teleport, a fork made inside a
subagent, an OpenCode fork) counts the same, but the session and agent it is listed under
may be the copy's. Then one skill loaded more than once in one turn of one agent, by any
mechanisms, is one load, counted under the first one's mechanism: two `Skill` calls, or a
typed `/NAME` and a `Skill` call. The same skill in two subagents of one turn is two
loads. A subagent's or a spawned thread's loads count toward the main session it descends
from. A transcript that names no session counts as a session of its own, listed as
`file:` and a digest of where the index keeps it.

**The rows.** One per harness, skill name, folder and mechanism (`via`: `skill`, `typed`,
`preload`, `injected`, `listed_read`, `skills_read`), with `counts` (one per day), `loads`,
`last_at` and `in` (indexes into `sessions`, the main sessions that loaded it). `dir` is
the folder the harness loaded the skill from, spelled one way: `\` read as `/`, no
trailing `/`, and lower-cased when it starts with a drive letter. It is null for a skill
with no files, such as one an MCP server serves.

**Which harnesses are counted.** `harnesses` names the harnesses whose skill loads the count
reads. A harness the index holds requests of and this list leaves out (Pi, Copilot) has no loads
counted, and neither `complete` nor `missing` speaks of it, so a page draws no zero for a
skill placed there.

**Whether every transcript was read.** A count can only miss loads, never add them, so
`complete` is true only when the count read every transcript in the window, and
`missing` says what it did not read otherwise, each entry a code with its harness and a
count or a date:

- `index`: there is no index yet, or one at an older version, with the note naming
  `moxi usage index`. The report is then empty.
- `root`: a harness's live lane was not listed whole at the last pass.
- `held`: transcripts changed in the window whose rows are held (a file the pass could not
  read, a listing that came back empty), not counting a rollout Codex compressed after its
  rows were read.
- `unread`: no pass has run to its end, the last pass started has not (one runs now, or
  it stopped short), or transcripts changed in the window still wait to be read again for
  their loads after an upgrade.
- `old`: the last whole pass ended more than 10 minutes ago, or none has.
- `compressed`: Codex rollouts changed in the window that Codex compressed before the
  index read them.
- `kept`: Claude Code keeps fewer days than the window (`cleanupPeriodDays`; 30 when
  unset), with the day the count runs from; with no count or date when the setting can't be
  read.
- `archived`: Codex rollouts in Codex's archive folder changed in the window, which no
  reader reads.
- `unsure`: records the count left out because it could not tell them (a Codex command
  that names a listed skill's file but that Codex recorded in another form, a read in a
  thread whose skill list can't be read, a forked rollout's load with no id) and loads
  with no time, which no day can hold, one entry per harness, name and folder. These do not clear `complete`; a page draws no zero for the
  skill they name.

A harness with no transcripts on the machine (its live lane `absent`) is not missing.
Neither is a Claude Code transcript outside the index's lanes: one in another account's
folder (the core `accounts` list; sessions' `claude.account_dirs` is retired) or in
Cowork's folders (sessions' `cowork.enabled`). Its loads are not counted and `missing`
does not name it, so with either setting on, `complete` can be true while such a
transcript holds loads in the window.
Codex deletes no rollout by age. sessions reads no OpenCode retention setting, so the
count takes OpenCode as keeping its sessions.

After an upgrade that changes how sessions reads loads, the next pass reads every
transcript again (in `index.workers` processes when there are many), and `unread` holds
until it has.

## Commands

    moxi usage accounts [--json]
    moxi usage limits [--harness claude|codex] [--no-pull] [--json]
    moxi usage points [--usage-account ID] [--harness H] [--window 5h|7d]
        [--no-pull] [--no-pass] [--json]
    moxi usage points jobs [--work LABEL] [--since WHEN] [--json]
    moxi usage points group GROUP [--json]
    moxi usage points record REPO [--json]
    moxi usage room HARNESS [--mark WINDOW=PERCENT]... [--pace WINDOW=PACE]...
        [--wrap WINDOW=PERCENT]... [--when-unknown wait|go]
        [--min-usage-points-left POINTS] [--when-usage-points-unknown wait|go]
        [--work LABEL] [--no-pull] [--json]
    moxi usage context SESSION [--harness H] [--agent ID] [--json]
    moxi usage restart-point [SESSION [--agent ID] [--harness H]] [--json]
    moxi usage marks [SESSION] [--harness H] [--json]
    moxi usage prices [MODEL] [--provider P] [--json]
    moxi usage prices update [--dry-run] [--revert] [--json]
    moxi usage index [--rebuild] [--force] [--no-wait] [--check] [--json]
    moxi usage skills [--utc] [--no-pass] [--json]
    moxi-usage-notice [--dry-run]

`limits` prints one line per harness: each window's percent used (used, not left), when
it resets, when it fills at the recent rate, and the age of the oldest reading on the line.
The age counts from the last report of that reading's figures.
`--no-pull` never asks Codex for a new reading.

`accounts` reads every declared sign-in on demand and prints the state, tier, provider
plan id, a pending tier confirmation, and a configured-tier mismatch. Its JSON answer
also carries the confirmed tier, the pending candidate, and the last tier-change time.
Where an account's folder is signed in to another account, or to the same account as
another account's, it says so with the ways out, and the JSON carries `changed_since` (the
start of the open changed span, in epoch seconds) and `same_as` (the id of the other
account); both are null otherwise.

`points` prints one table per window length, `5h` then `7d`, each with every account, and
then a table for any other length with the accounts that have it. Its columns are the
account, harness and plan, used and left points, burn per hour, fill time and the
evidence: the reading's age, reset and provider pace, and the rate's state, intervals and
movement with its reasons. Every number shows one decimal and its labels, and a share
above zero that rounds to 0.0 shows as `under 0.1` (JSON keeps the full figure); a figure a rate
isn't ready for shows the rate's state, and an unknown one `?` with why. `jobs` prints a
line per work label and harness: its typical job's cost and the low-to-high range on every
window of every account (`Work 7d typical 4.3 of 100 (range 2.1-7.0)`), or `?` with why,
and the runs with no end recorded. `--since` looks back to that time instead of 30 days.
`--no-pass` reads the index as it is; `--no-pull` does not run a provider usage command.
JSON keeps every figure at full precision with its three bounds, provenance labels,
uncertainty and absent classes, and the runs read as an audit log; it never carries a
weighted size, a rate or a dollar figure.

`room HARNESS` prints whether that harness has room under the marks you give, and `wrap`
on its own line when a wrap mark is over. It exits 0 when there is room, 1 when there is
not, and 2 when the rule's shape is refused. A recent signed-out read (at most two hours
old) has no room even with no marks; otherwise no marks is room. `--json` prints the
answer as one object and exits the same way. `--no-pull` answers from the store as it
is. The rule's fields are under Room.

`prices` with a model prints its facts and where each came from; without one, it prints the
layers in effect. `prices update` fetches LiteLLM's file from `prices.url`, converts it, refuses a
result with under half the shipped table's rows, prints which models were added or repriced,
which models LiteLLM no longer lists (against the snapshot it replaces, or the shipped table
when there is none; the table may still price them from a lower layer), any supplement row
it left out because its model is gone from LiteLLM, and which of the models in your token
index it reprices, prices for the first time or leaves unpriced, and writes the snapshot
layer. `--dry-run` prints and writes nothing. `--revert` removes the snapshot layer, so the
shipped table rules again. A fetch that fails exits 75.

With `prices.fetch_unknown` on (it ships off), the launcher's five-minute watch has usage
make the same update for the models its live launches' sessions were told have estimated
marks (`fetch_unknown_prices`, interface 22), at most once a day per model: each try is
written to `STATE/usage/price-fetches.json`, under a lock, before the fetch, so two passes
or a crash never try a model twice in a day, and one fetch counts for every model asked
about. The fetch and its conversion end after 60 seconds in all and write nothing past it,
and it leaves out the token index's models. A failed or refused fetch changes nothing and
tells nobody; the next try is a day later. The fetch brings the whole price table, so other
models' costs can change too. Where the launcher or its watch timer isn't installed, nothing
is fetched.

`index` runs a pass, prints what it did in one line, then the index's status: each lane's
state, its files, the requests it holds and how many are copies counted once, the rollouts
left out as imported, the rows held and why, the rows left as they are because another
root read them, each file whose every request another file
holds (named as a duplicate of the file that holds its first request), the last pass and
the index's schema version
(also `api.report("status")`). Only one pass writes at a time: another waits
up to `index.wait_s` (30) and then exits 75; `--no-wait` exits 75 at once.
`--rebuild` reads every source again from its start, in `index.workers` processes (0 picks
one per core, up to 8). A schema change that would drop the rows of an archive lane whose
drive is offline is refused (exit 3) until the drive is back, or until `--rebuild --force`
drops them. `--check` compares the stored claims with the claimed view and exits 1 naming
the keys that differ.

`moxi-usage-notice` runs one pass of the configured limit notices. The core's timer runs
it every five minutes when `notices.enabled` is true. `--dry-run` prints what comms would
send and records and sends nothing.

### Who may run it

An agent the launcher starts runs `moxi usage` at its launch's `usage_cli` level, which
the launch stamps as `MOXI_USAGE_CLI`:

- `off`, the default: every command is refused, `--help` and a bare `moxi usage`
  included.
- `own`: only a command that names the agent's own session: `context`, `restart-point`,
  `marks` or `requests` with its id (with `--agent` for one of its agents), and `terms
  --session` with it. Own means an id the launch log holds for the agent's launch, or
  for any run of its queued job. Every other command, `--help` aside, is refused, and so
  is an id that isn't its own. Arguments are read first, so a mistyped one exits 2 and
  `--help` 0. `requests` and `terms` still run the index's pass first.
- `all`: every command.

A refusal is one line on stderr and exit 3, with `--json` or without; it prints nothing
on stdout. A value usage doesn't know reads as `off`.

The level comes from the launch alone. A command typed inside a launched harness, by the
user too, runs under that launch's level, and so does one in a harness a launched agent
starts from its own shell, which inherits the stamp. A session opened outside the
launcher, an agent's included, carries no stamp and isn't limited, nor is the user at
their own terminal. The page, the queue, the limit notices, the connector's tool and the
doctor are not limited. A change of level takes effect with a session's next launch.

What `own` can do depends on whether the launch log learns the session's id:

| Launch | `own` |
| --- | --- |
| Claude Code, Pi | works: the id minted at launch or a resume's and, on Linux and macOS, each id learned after a `/clear`. On Windows an id taken after a `/clear` isn't learned, so it is refused until the session is relaunched |
| Codex, OpenCode, Copilot under turns' host | works once the host has learned the id; where the host can't run (Codex on Windows), only `--help` |
| Codex in exec mode, any host harness without turns | only `--help`: no id is learned |
| any harness on the `acp` target | works, where the ACP host runs |
| Grok, Muse in plain mode, Antigravity | only `--help`: no id is known |

The level is a guard on honest agents, not a security boundary.

## The page

With the `ui` extra (`moxi-ui`, Moxi's browser UI shell), usage shows a page there, at
`/m/usage/`. It shows how much of each plan window is used and when it fills, and what the
sessions on this machine cost, from usage's own index and readings, and names sessions
through the sessions module. It is a row of tabs: Overview, Windows, Sessions, Projects
(Folders where the projects module is not installed) and Prices, then a tab for each
session you open and a Compare tab for two of them.

**The header** opens the page, over the band and the tabs: the title `Usage` and a line
that sums it up, `Claude's week leads · $412.80 this window · read 3:50 PM` (the leading
window, this window's cost and when the sessions were last read, each left out while it
is not known). The page is as wide as the shell's column for every page.

**The tab strip** runs under the shell's top line, with `+ Open…` after the tabs. `Prices`
carries a mark, `Prices ●`, while a model with tokens in the last 30 days has no price,
and its name then says so (`Prices, one model has no price`). At the strip's right end,
on every tab but Overview, a meter shows the leading window: `Claude 38% left`, a bar with
a tick at how much of the window's time has gone, and `resets 11:00 PM`, with the time to
the reset on hover. While that window fills before it resets, the reset is left off; the
bar takes no state's colour.

The leading window belongs to the harness whose readings are the newest: its weekly
window while that one is fresh, else its 5-hour window. No harness is put first by name,
so someone who mostly runs Codex is led by Codex, never by a days-old Claude reading. With
no fresh window at all (no turns and no Codex reading, or only old readings) there is no
meter and Overview leads with cost. The meter and Overview's head always show the same
window, and "left" is 100 less the used percent shown, which is rounded down, so the two
add to 100.

**The band** above the strip holds one line at a time, when there is something to say. It
is drawn as a plain box, its `▲` in the failure colour only for trouble with the index.
Trouble with the index comes first: a pass that could not start or was refused, what the
last pass had to say, a harness the pass could not read and why, or files held back and
why. The band says it in the index's own words, adds `The plan limits are still current.`
while a window has a fresh reading, and offers `Read again`. With nothing wrong there, the
band holds the fill line for the window that fills soonest before it resets: `Claude's
week fills at 6:20 PM at the last hour's pace, 4 h 40 m before the 11:00 PM reset`, with
`See the pace`, which opens Overview, on every tab but Overview. While the band holds an
index line, the fill line moves into Overview, under its head.

**The status line** at the foot of every tab says when the sessions were last read and how
many files usage holds (`Sessions read today 6:08 AM, 15,452 files`; the hover gives each
harness's count), then `Read new sessions` (`Reading new sessions…` while a pass runs),
`Costs are API list prices, not a bill`, and the keys. Above it, one dim line each while
it holds: the index's other troubles, past the one in the band; on Sessions, a list whose
total is not whole, and why (`These sessions' total is not whole: …`); the limits' notes;
a window that could not be read; and an address the page does not have (`There is no
such view here.`). Reads that failed or were refused for one cause show as one failure
notice, its cause said once, with the reads it names folded under it.

**`+ Open…`** (or `/`) opens `Open a session as a tab`: a field that finds a session by
name, folder or project, over the sessions of the last 90 days once it holds two
characters; with it empty, the sessions running now come first (marked `running`), then
the dearest since the leading window opened, or over the last 7 days without one. Enter
opens the first. A session's tab is named as the session is (below), with its full name
and folder on hover. Its `×`, or `w` while it is shown, closes it, and the next session
tab takes its place, else Sessions. The open session tabs, Compare, and each tab's own
state (its sort, filters, basis and switches) are kept until the shell's page is reloaded.

**Overview** runs top to bottom in this order: the plan limits, the fill line when the
band holds something else, the cost of this window, what needs a look, what the rest of
the window buys, then the history. Nothing sits between the limits and the cost but the
limits' own pieces.

- The head is a row of tiles, one a window, none of them in a state's colour. The leading
  window's tile comes first and is the widest: it names the window, `38% left of Claude's
  week`, with a bar, then `Resets today at
  11:00 PM, in 16 h 51 m. Fills at 6:20 PM at the last hour's pace. Read today 6:06 AM from
  <session>.` (the fill clause only when its row has a fill time before the reset; `Read`
  is when those figures were last reported; before it, in a period that began with an
  unscheduled reset, `Reset early Fri 10:01 PM from 88% used, ahead of Tue 12:52 AM.`,
  which another window's line says too), and
  `how this is worked out`, which opens the window's working under it: its start and
  reset, its readings and the session the last one came from, why it has no fill time,
  and, on a harness's main limit, this machine's sessions that used it (the ten dearest,
  under a total that counts them all).
- The burn-up curve, in a box with the pace beside it: each reading of the period, the even pace, a gap named where there
  were no readings, the percent used now and the reset. Over it a fan of paces, each
  ending at the reset with where it lands, or at the time it fills, each such label drawn
  over the lines in a halo of the box's colour. A switch, `Pace from`,
  picks the pace the curve stresses and the sentence beside it speaks of: `Last hour`,
  `Last 24 hours` or `Whole window`. The sentence says where that pace ends (`At the last
  24 hours' pace you end near 74%. 26% would go unused.`), or when it fills, and the rate
  that would use the rest by the reset, or make it last until then. While the last hour
  alone would fill the window, a line says so, with `Show that pace`.
- A tile for each other window read (the leading harness's other window, the other
  harness's, any other limit), named by its harness: `Codex`, `42% left`, `of the week,
  resets 10:50 PM, fills at 9:10 PM · flat since Sat`, and a bar. These tiles follow the
  leading window's, before the curve. The fill clause shows exactly when the window's
  row has a fill time, and `flat since` when the percent has not moved for longer than the
  recent pace runs. Each tile opens its window's working under the row, as the head's link does.
- The cost of this window: `This window so far, Claude` over `$4,178`, its trend against the
  last window at the same point (`▲ 54% on last window at this point`), and a sparkline of
  each of the last windows to that point.
- `Needs a look`: first, where the launcher module is installed, the sessions running now
  that are past their own 2× restart mark, their names heavy (`builder-1 and planner are
  running past their 2× restart mark`); where the cache module says one went cold, it says
  so and what resuming it costs (`builder-1 went cold. Resuming it costs $3.25.`); a cold
  session with no price is named as having none (`Resuming builder-1 costs $3.25; planner
  has no price.`), so one session's figure never reads as the others'. For exactly two,
  `Compare them` opens them side by side. Then the models with tokens and no price in the
  last 30 days, as one notice under the box (`acme-large-1 has no price`, or `3 models
  have no price`) that says once what that does to the totals; under it `Price it`, which
  opens Prices with the price form open for its model, or with several a line for each
  model with its tokens and its own `Price it`. A model of requests that named none has
  no `Price it`.
- `What the rest buys`: `38% left buys about 31.0M output, about $2,560 at API prices, at
  this window's rate; $840 to $5,430 at the rates its climbs ran at.`, with `how this is
  worked out`, which lists the window's sums and each climb. It is drawn once the window
  has climbed at least 3 points.
- The history: `Dearest session` since the window opened, which opens its tab; `Each day,
  last 30`, a bar a day, with `Chart shows` (Cost or Tokens) and `Split` (`By kind`,
  `By model`, or `By project`, `By folder` without projects; off under Tokens, which always
  splits by kind), a dashed line where a window reset, `+?` over a day whose cost is not
  whole, each bar's parts on hover and `Table` beside it; `Token kinds`, one line (how much
  of the input was read from cache, and the dearest kinds, wrapping rather than cut, the
  count at its end) that opens the four kinds with
  their tokens and cost and what caching saved, as an estimate; `13 windows, a column
  each`; and `Dearest this window`, the window's sessions dearest first, each opening its
  tab, with `All sessions`. On Overview and Windows each of these is a section: its name a
  heading over a box.

With no fresh window, Overview leads with cost: today, the last 7 days and the last 30,
each beside the period before, today's two dearest sessions, and when the sessions were
read, with any window read shown above as a row; the history follows.

**`13 windows, a column each`**, on Overview and Windows alike, is a weekly window's last
13 periods: a column a window and a cell a day, each day in
the column of the window that holds its local noon, so a day the reset cuts in two sits
in one column. Each row names its weekday, each month is named over the column where it
starts, unless its name would touch the one before it (where the first column's would
touch the next, the first's is the one left out, so a whole month keeps its name), `now`
sits under the open column, and today is outlined. `Table` lists every day
to today, oldest first, with its window (`Nov 14 to Nov 20`) and estimated cost. On
Windows a column picks its window. On Overview and Windows the tables are drawn in the
kit's table look.

**Windows** cuts time at a weekly window: the leading harness's, else the next one read
whose start is known. Its heading names the cut, `Weekly windows, Saturday to
Friday, cut at the 11:00 PM reset`. Under it a bar a window, the session harnesses stacked,
with `Bars show` (Cost or Output tokens), the usual window dashed, `62% so far` over the
open one, and `Table`; a line says how far back the plan percent goes (`Plan percent only
for this window: readings are kept 8 days.`). The bars are in the palette's full series
colours, and the picked window's bar is outlined in the accent. Then the 13-window
calendar. A bar or a column picks its window for the inspector beside them, a framed
panel that opens on the current one:
`Nov 14 to Nov 20`, `Open now. Claude at 62%.` (or when it closed and at what), each
harness's cost against the usual and against the window before, output and requests,
today's, the 7 days' and the 30 days' cost, the models used, and the dearest sessions,
each opening its tab. The window picked and the measure are kept as you move between tabs.
Under them `Daily estimated cost — trailing 53 weeks`: each day's cost over the 53 weeks
to today, in five shades set by the days that cost something, a month named over its
first column; every day is a button that opens Sessions over that day, and `Table` lists
the days. Without a window to cut, Windows shows the cost rows and the 53-week map alone.

**Sessions** lists sessions in a table. Chips pick which: `This window 54` (since the
leading window opened; the tab opens on it), `Running now 2` (where the launcher module is
installed), and `Last 30 days 212`; a range menu after them (Today, Last 7 days, Last 30
days, Last 90 days, All time, From … to) sets any other range and lets go of the chip.
Then a harness switch (`All`, then each harness), a project select
(`Every project`, or `Every folder`) and a model select (`Every model`), each drawn only
when there is more than one to choose or one is set, and `Find a session`, which keeps the
sessions whose name, folder or project holds what you type (2 to 200 characters), over
every session of the range. These sit in two rows over the list, the chips and the range
menu first, and wrap rather than cut a control. A sentence says what is listed (`54
sessions since Claude's week opened Mon 11:00 PM, dearest first.`; `The 2 sessions running
now.`).

Its columns: Session (its name, with a `codex` chip on a Codex session, set in from the
box's edge so its check box and the row cursor sit inside it), Project or Folder, Started,
Active, Requests, Output, Context (a bar with a tick at each of the
session's own 1×, 1.5× and 2× restart marks that falls within its window, how full it is
and the marks on hover, and `past 2×` beside it naming the highest mark it is at or over,
in heavy words past 2×, with no warning colour) and Cost (a bar); Running now leaves out
Active and Output.
Where the cache module is
installed, two more: Cache (`warm 56 m more`, `cold 9 h`) and To resume, what a cold
resume would pay to write the context to the cache again (`$3.25`, `no cost` while it is
warm, as Cache says beside it). A header sorts by it, highest first, and again the other
way. The rows sit in a box of their own, in the kit's table look, that draws only those
in view; from 1280 px a row is one line, and on a phone the columns it has no room for are
left out. With no
session to list the box gives way to `No session here.` They are read 500 at a time: the
next 500 are read as you scroll near the end of those read, or on `Load more` under the
box. A row opens its
session as a tab; check two rows and `Compare` opens them side by side. `j` and `k`, or the
arrow keys on a row, move a row cursor, `x` checks its row and Enter opens it.

**Projects** (Folders without the projects module) follows its range select (This window,
the tab opens on it, Today, Last 7 days, Last 30 days, Last 90 days, All time, From … to),
on a line of its own above the charts and the table at every width, since it sets both;
the two days of From … to stand directly under it. Then a small chart for each of the
range's dearest projects (or folders), all on one scale, by day, or by month past 92
days and for All time. The heading names the range
(`Projects, each day, Last 7 days`), and each chart's figure gives its cost over it and
this window (`$3,603 in the last 30 days · $423 this window`), this window's days shaded;
on This window a chart shows the window alone. Then `This window, dearest first`, named
for the range, a table of each project (or folder), its cost and output, and how many
there are under it, or `Nothing was used in this range.` in its place; a long name wraps
in its column and over its chart, whole, and the figures keep one line. Each is a section,
its heading over a box, the charts beside the places and on a phone above them; their
tables are in the kit's look. A chart or a row opens Sessions filtered to it. A folder is
written under your home folder, as `~/…`, as the answer's `home` gives it.

**Prices** covers a range of its own, the last 30 days until you pick another from its
range menu (Today, Last 7 days, Last 30 days, Last 90 days, All time, From … to). The
models of the range with no price are one notice (`acme-large-1 has no price`, or `3 models
have no price`) that says what their tokens count as and what that does to the range's
total. Under it, each as a heading over a box, `Dollars per million tokens`, the rates of the range's
models (Model, Input, Cache read, Write 5 min, Write 1 h, Output, and From, where each
came from), with `not in the table` for an unknown model and `priced at nothing` for a row
priced 0; and `Models, last 30 days` (or the range picked), each model's cost and how it
was priced. Three acts open under them, one at a time: `Find a model`, a search over the
whole table; `Check against a bill`, every term of each price group of the range, with how
it was priced and any rule applied, a subtotal per model of several groups and the total;
and `Details`, where each rate came from, its tiers and periods, your own `[[model]]` rows
and any rows skipped. The strip's `Prices ●` keeps to the last 30 days whatever the range.

`Add a price for it` under the notice (`Add a price for <model>` for each when it names
several) opens the price form: a box for each price in dollars per million tokens (Input,
Cache read, Cache write 5 min, Cache write 1 h, Output), and `Save the price`, which adds
one exact `[[model]]` row of your own to usage's config, kept apart from the shipped table
and the snapshot so a price update never overwrites it. Every box needs a number; use
0 for a class the model never bills. Saving for a model that already has an exact row
of yours in effect today replaces the prices of the row its price comes from (a dated
row whose period covers today before an undated one), keeping that row's other keys and
its period; with none, a row whose period does not cover today or a prefix row is left as it is
and the save adds a new undated row. `Fill with <model>'s prices` puts in the prices of
the priced model with the most tokens in the last 30 days, and a select beside it those
of another priced model of the range; filling saves nothing. A refused save shows the
page server's words under the box they name, or under the form: a box left empty, a
price that is not a number of 0 or more, a config that can't be read, or `the config
changed; try again` when the file changed between the read and the write. Once a price
is saved the page reads its figures again, so the model shows priced by `your row`.

**A session's tab** names the session, its cost, and a line with its folder (where the
name doesn't carry it), its models, the effort a launch set, its span and its requests
(`proj-a · <model> · Tue 8:23 PM to Wed 3:16 PM (18 h 52 m) · 5,355 requests, 666 by the
main agent`), with `Compare with…` and, where the Sessions page is in
the shell, `Open in Sessions`. Under it `Each request, and the context it carried`, the
main agent's requests as bars over its context, the context window and its compactions,
and a line at each of the session's own marks (`1× 116k`, `1.5× 220k`, `2× mark 279k`)
with `passed 2×` where the context last went over the highest mark it passed; its restart
point (`Restart point 116k · 1.5x 220k · 2x 279k for this session`, and the highest mark it
is past); where its context ended (`Ended at 766k of 1.00M: 6.6× the restart point (116k
for this session).`, adding, past the 2× mark, that a call's read cost is over twice the
least it can be); `Went to`, its cost by class; and its subagents (`2 subagents,
$260 of $334`), a map with a cell each, named by its model and start time, which opens
that subagent's requests in a section of their own under the tab, and `Show` for their
rows, each named as its cell is with its models beside the name. Where the cache module
is installed, a line says whether its cache is warm or cold. Each part is a heading over
a box; the ended line past the 2× mark and a cold cache's line need you, so they lead with
the problem mark in heavy words. At its foot, `Table`, `Check against a bill` and `Copy
id`. A session usage holds no requests for says so.

**Compare** puts two sessions side by side: each side's requests and context on shared
scales (hours since each started, the same cost and context scales), each side's marks on
its curve, each side's subagents, and `On one scale`: Cost, Cost an hour, Active,
Requests, Output, Context at the end, Subagents and, with the cache module, To resume, the
larger of each in bold. Under it a sentence says which of the two is past its 2× restart
mark (`Both are past their 2× restart mark.`, `builder-1 is past its 2× restart mark and
cold.`, cold only where cache says so), and there is none when neither is. A side's name
opens its own tab.

A session's marks are its own restart point's (see "Context and the restart point"),
worked out from its main agent's requests in the index; a session whose point gives none
has no marks, ticks or sentence, and nothing stands in for them.

A session is shown by the name typed for it in its harness, else by its folder's last
segment and when it started (`proj-a · started today 09:14`, `proj-a · started Nov 3
08:52`: the start's day is worded as the Sessions page words it), never by its id; `Copy id`
copies the id. A sum that is not whole reads `at least $19.54`, and one nothing in which
could be priced, `no price`. Some tables, Sessions' among them, also put a dim `*` after
such a cost, with why on hover and, for a screen reader, in the cell's text (`no price,
not whole: nothing here could be priced`); no table has a column for it. A time is shown in the browser's
zone and its way of writing a time, and its day is worded against the page server's date:
nothing for the same day, `yesterday` or `tomorrow`, the weekday within six days, else the
date. A range that holds nothing says `Nothing was used in this range.` A piece is drawn
once its read has answered: until the first answers, `Reading…` stands where the page will
be; while a tab's new reads are out, what it showed stays, faded, until they answer.

**Empty and failed states.** With no index, or one an older usage wrote, Overview is the
only tab: under any limits read it says `Nothing counted yet`, what usage does, and gives
`moxi usage index` to copy, and offers no pass. With an index that holds no request yet,
it says `Usage hasn't read any sessions yet`, what it reads, naming the harnesses the index
lists (`It reads the sessions Claude, Codex, OpenCode, Muse Code, Grok Build, Antigravity,
Pi and Copilot CLI keep on this machine.`), when it
last looked if it has, and `Read sessions now`; once a pass counts a request, the other
tabs come in. When the index fails (a harness not read, files held back, a pass that
failed or was refused), the band says so with `Read again`, and the plan limits stay
current.

**Another module's read.** Where the launcher module is installed, the page reads the
launcher's `/api/running` when it opens and when its tab is shown again, and follows the
launcher's `running` topic. A session one of those running launches holds (the same
harness and session id) is shown, where no name was typed for it, by the launch's name as
the launcher gives it (`builder-1`), in its rows, its tab and `+ Open…`; Sessions' `Running
now` lists them, and Overview reads each one's session for its `Needs a look` row. Where
the cache module is installed, the page reads cache's `/api/clocks` and follows its
`clocks` topic for the Cache and To resume columns and the cold or warm words. Each fails alone: while the launcher's or cache's read fails, only its pieces are
gone, nothing stands in their place and no line names it, and the next good answer puts
them back.

**A small install.** Without turns the page can show limits read directly from Claude
Code. Without projects the tab, the select and the split are by folder.
Without the launcher there is no `Running now`, no launch's name and no `Needs a look` row
for running sessions past their 2× mark; without cache, no Cache or To resume and no cold
or warm words or resume cost; without the Sessions page, no `Open in
Sessions`. Nothing says why, and the page reads nothing from a module that is not there.

**Phone width.** Nothing on any tab scrolls the page sideways at 390 px. Below 880 px of
page width the meter moves out of the strip onto its own line under it, and the tabs
scroll inside the strip; every tab stays reachable by swipe, the arrow keys, 1 to 5 and a
tap. At 720 px and narrower, Overview stacks in its order (the leading window's tile, the
other windows' tiles, the curve, the pace and its switch, then the cost and the rest); Sessions leaves out
Started, Active, Requests and Output and wraps the session's name and project, so each row
shows the session and its cost; and a session's tab stacks its head. The bars on Windows
and the 53-week map are wider than a phone: each scrolls in its own box, which opens at
its newest end.

**Themes.** The page draws only in the shell theme's colours, in both palettes (`plain` and
`midnight-neon`, ui's `theme.palette`) and in each by day and by night (`theme.mode`). The
accent marks only what a click or key acts on: buttons and links, the selected tab and
switch segment, and focus. Bad news (a model with no price, a cold cache, a session past
its 2× mark) takes no warning colour on any tab: it is told by its place, its words and a
mark, the notices' own marks and the problem mark in heavy words. Cost classes and
models take the theme's series colours: greys in `plain`, its hues in `midnight-neon`.
Fields, selects and check boxes take the theme's colours too.

Its addresses, after `/m/usage/`:

| address | opens |
|---|---|
| none | Overview |
| `limit/<harness>/<limit_id>/<minutes>` | Overview, with that window's working open |
| `kinds` | Overview, with the Token kinds line open |
| `windows` | Windows |
| `sessions` | Sessions |
| `sessions/<harness>/<id>` | that session's tab |
| `sessions/<harness>/<id>/<agent>` | the same, with that subagent's requests open |
| `projects`, `folders` | Projects or Folders, whichever the install has |
| `prices` | Prices |
| `models` | Prices, with the Models table in view |
| `compare/<harness>/<id>/<harness>/<id>` | Compare, with both sessions' tabs |
| `project/<key>` | Sessions over the last 30 days, filtered to that project |

The keys: 1 to 5 the fixed tabs, `/` opens `+ Open…`, `w` closes the session's tab that is
shown, and `j`, `k`, `x` and Enter on Sessions (the arrow keys move the cursor too from a
row). None works while a field has the focus.

A move to another tab, or into a session's subagents, adds a history entry at its address,
so Back returns to where you were, and Forward goes on again. Opening a window's working,
the Token kinds line or the Models table, or another subagent of the same session,
rewrites the address in place and adds no entry. A reload, or Back and Forward, opens
what the address names, though not the scroll. The range, the filters and each tab's own
state are not part of the address. An address the page does not have opens Overview with
a line at the foot. So does `project/<key>` for a key usage holds no cost under, or on an
install without projects; a key it knows sets the filter and is then written as
`/m/usage/sessions`.

What it leaves out: a heading of its own (the shell's top line names the page); a title
the harness made up, as a session's name; a decimal on a percent; a line for a harness
whose folder was never on the machine; and the `daily`, `terms` and `session/<id>`
addresses of the page before it.

Two blocks go under usage's Components on the shell's Modules page: the limits, one
meter per window (with its reset ahead of schedule, when its period began with one), and
the cost of today and the last 7 days, with how old the index behind it is, flagged once
its last pass is over 10 minutes old. Without the extra, nothing of usage changes.

**On the Projects page.** With projects' page in the shell too, usage places a
`project-facts` component on the Projects page. A project's closed row says what it cost
today (`$8.49 today`), and nothing when it cost nothing today. An opened project gets a
`Cost` row: today, the last 7 days and the last 30 days, each left out where usage holds
no figure for it, then `an estimate`, with a `Usage` link to this page at
`project/<key>`. A figure with a session usage couldn't price in it ends in `+`. Remove
lists `what they cost, still listed under <key> on Usage` among what stays, since usage
keeps the key a session's cost was stored under. Under the projects, each folder in no
project gets what it cost in the last 7 days, where that is above zero or has a `+`. The
figures are usage's own, read as its Home row reads them: the component reads only
`/api/projects`, from today, from 7 days back and, only while a project is open, from 30
days back. It reads when it is placed, every 60 seconds while the tab is visible, and
once when the tab is shown again. A read that fails drops the figures it gave, and the
next good one puts them back.

### The row on Home

usage has one row on the shell's Home, `Usage`, which is a link to the page. It reads
`summary` when Home is shown and every 30 s while the window is visible, and says:

| what usage holds | the row |
|---|---|
| a window read, none filling early | `Claude 5-hour 49%, resets 21:34 · weekly 60% · today $19.54`, and `read 19:08` at the right |
| a window filling before it resets | `Claude weekly limit fills tomorrow 17:51, resets Wed 23:58 · today $19.54`, the first part heavy; the row needs you (40) |
| today's cost, no window read | `today $19.54` |
| neither | no row |

The windows are the main 5-hour and weekly ones of the harness reported last, each only
while its reading is fresh; a window with no fresh reading is left out with its ` · `.
With both windows filling early, the one that fills first leads and the other follows it
(`, 5-hour fills 20:40`). `today $19.54+` means a model of today's has no price, so the sum
is short. A time today is the time alone, on the next day `tomorrow 17:51`, and later
the weekday (`Wed 23:58`), in the browser's zone and its way of writing a time. `read
19:08` is when those figures were last reported. When no harness has a fresh reading,
the row shows the cost alone.

Its report to Home (ui's `docs/home.md`, "Items and figures") also carries:

- **A meter per plan window**, for every harness with a main window read, in the order
  the limits list harnesses, the 5-hour window before the weekly one: `label` the window
  (`Claude 5-hour`, `Codex weekly`), `value` the percent used rounded down, `unit` `%`,
  `max` 100, `tick` how much of the window's time is gone (left out when its start is not
  known) and `harness` the harness's name.
- **An item per window that fills before it resets**, of any harness, the earliest fill
  first, while the row needs you (40): `key` `<harness>/<window>` (`codex/7d`), `title`
  the window, `words` `limit fills tomorrow 17:51`, `detail` `resets Wed 23:58` and
  `harness`. A window of a harness not reported last that fills early leads the line too.

The row shows on the phone as at the desk: `summary` is the one route of usage the
gateway serves.

The page server's reads and acts, each a route under `/api`:

| route | input | answers |
|---|---|---|
| `limits` | none | each plan window now, from the stored readings, with `opened` |
| `window` | `harness`, `limit_id`, `minutes` | one fresh window: when it opened, the first and last reading of its period with the session the last came from, and the sessions that used it |
| `readings` | `harness`, `limit_id`, `minutes` | one fresh window's current period: its readings, oldest first, the newest percent and when it was reached, three paces (`recent`, `day`, `window`) and the percent an hour that would use what is left by the reset |
| `per-percent` | `harness`, `limit_id`, `minutes` | what a point of one fresh window cost on this machine: typical, and the climbs that ran at the lowest and the highest output a point, each with its own cost a point, and what the points left buy at each, in output tokens and dollars |
| `periods` | `harness`, `limit_id`, `minutes`, `count` (1 to 53, 13 unless asked) | the last periods of one fresh window, the current first: each harness's cost, output and requests over each, whole and up to the point the current one has reached, the last percent of each, and each harness's usual |
| `daily` | `by` (`day`, `month`), filters | tokens and cost by day or month and model |
| `sessions` | `top` (1 to 500, 200 unless asked), `skip`, `sort`, `order` (`asc`, `desc`), `q`, filters | sessions, dearest first unless `sort` names another column: the `top` after `skip`, `count` of them all, `more` after those sent, each with its `context`, `marks`, `turns`, `subagent_share` and what names it |
| `session` | `session`, filters | one session by agent and model, with its `context`, its `marks` and what names it (`ref`) |
| `projects` | `by` (`project`, `folder`), filters | tokens and cost by project, or by folder alone, with the account's `home` folder |
| `models` | filters | tokens and cost by model, with where each price came from |
| `terms` | `by` (`model`, `day`, `month`, `agent`), `session`, filters | every term of each cost, and `saving` on the total |
| `requests` | `session`, `agent`, filters | one row per request of a session's agent |
| `prices` | `models`, `providers`, `q` | the model table's rates, for some models or a search; it reads no index |
| `model-price` | POST body: `id` and every price (`input`, `cache_read`, `cache_write_5m`, `cache_write_1h`, `output`), each a string | `{model, saved}`: writes one exact `[[model]]` row to your usage config (replacing the prices of the exact row in effect today that the model's price comes from, a dated one before an undated one, and else adding an undated row), prices in dollars per million tokens; a 422 `{refused}` with the reason for a box left empty, a price that is not a number of 0 or more or a config that can't be read, and a 409 `{conflict}` when the config changed between its read and its write; a refusal writes nothing |
| `restart-point` | `harness`, `session`, `agent` | `{harness, session, model, marks, reason}`: the session's restart point (or its agent's), worked out from its own requests in the index, each of `marks` a `{mark, tokens, reason}` for `1x`, `1.5x` and `2x`, with `reason` when there is none |
| `status` | none | the index: its lanes, held rows and last pass |
| `skill-loads` | `tz` | `{tz, days, rows, sessions, harnesses, complete, missing, last_pass, running}`: each skill's loads in the last 30 days, cut in `tz` (the shown zone when none is given; a zone this system doesn't know is a 400), as `moxi usage skills --json` gives them, with `running`, whether a pass this server started runs now. `harnesses` are those whose skill loads are counted. `dir` carries the mark `path`; names, harnesses, counts, times, session ids and the `missing` codes carry none |
| `cost` | none | today and the six days before it, by day and model |
| `summary` | none | Home's row: `{now, limits, plans, cost}`: `limits` the main windows of the harness reported last (`harness`, `observed_at` the first read, `seen_at` the last report, `windows` of `window`, `used_percent`, `resets_at`, `full_at`, `opened`), `plans` every harness's in the same shape, in the order the limits list harnesses, and today's cost (`day`, `dollars`, `complete`); `limits` and `cost` are null and `plans` empty when there is none |

The filters are `since`, `until`, `harness`, `project`, `folder`, `model` and `utc`.
`since` and `until` each take a date (`YYYY-MM-DD`, the whole day included) or a time
(ISO 8601 with its offset, such as `2026-10-01T09:00:00+02:00`), which cuts at that
instant, `since` included and `until` not; a time with no offset is refused. `folder` is a folder's whole path and keeps the sessions run in it,
whatever project they were recorded under; a folder above matches nothing under it.
Every answer but `prices`, `restart-point` and `skill-loads` carries `today`, the page
server's local date; `skill-loads` ends its `days` with today in its zone. `POST /api/pass` starts a pass, and `GET /api/events` is the stream, with the
topics `limits` and `index`.

`limits` and `summary` make no Codex pull, so neither waits on turns or starts a Codex
app-server: the stream's poller pulls and publishes the `limits` topic. `window` and `restart-point` write nothing: `window` opens
the readings store only when it exists, and `restart-point` reads the index and the
model table. It reads every request of the session's main file (or its agent's files), in
order, whether the index counts its tokens to that file or to another one, except a
fork's parent requests (a Claude fork's `forkedFrom` ones, a Pi fork's carried ones). The
first child request keeps the copied context as
its whole prompt, matching the live warn-at fold. A session's `context` is the whole prompt of the newest request of its
main file and the window it ran against, null when that is not known, and `resume`, what
a cold resume would pay to write that context to the cache again: `{dollars, write, model,
reason}`, the tokens at the cache-write price of the newest request's model, at that
request's time and in its tier. `write` is `1h`, the 1-hour price, when more than half
of the main file's cache writes were at the hour, else `5m`; `dollars` is null with a
`reason` when the model has no such price. A session's `marks` are its own restart
point's marks, worked out as `restart-point` works out its main agent's: a `{mark,
tokens}` for each of `1x`, `1.5x` and `2x` it gives, or none, and then `marks_reason`
says why (too few calls, no cache reads stated, a model the table can't price). They are
read for the rows sent only, one read a row. Its `turns` is how
many distinct turns its main file's requests carry, whatever the range, 0 when none
says its turn; its `subagent_share` is the part of its cost in the range that its
subagents ran up, from 0 to 1. `window`'s sessions
are given for the harness's main limit when its start is known and there is an index to
read, else null.

`sessions` sorts by any sum of its rows, or `started`, `active`, `turns`,
`subagent_share`, `project` or `context` (the whole prompt of the newest request), a row
with no value last either way. `q`, 2 to 200 characters, keeps the sessions whose typed
name, folder or project key holds it, whatever the case; the total, the unpriced models
and the rules are then those of the sessions it keeps, and `filters` names it. `q` and the
`context` sort work over every session of the range, not only the rows sent.

`readings`, `per-percent` and `periods` read one window, picked as `window` picks it, and
refuse (422) one with no fresh reading. They write nothing and make no pull. Each pace of
`readings` says where it runs from: `recent` is the row's projection over the last
`limits.projection_minutes`, run from now; `day` and `window` are the rise over the last
day and since the window opened, run forward from the newest reading, since no reading
says where the window stands after it. Each gives its rate an hour, where it lands at the
reset, when it fills if that comes first, and the reason for a figure it can't give.
`per-percent` cuts the window's readings into climbs, from a reading to the next at least
3 points higher, and sums the harness's requests between them from the index; `typical`
is the window so far over its newest percent, and `low` and `high` need two climbs. The
plan's percent counts the whole account and the index this machine alone, and the answer
says so. Spend is summed only against a harness's main limit, and only with an index to
read; elsewhere the figures are null with the reason. `periods` steps back from the
window's start by its duration; `usual` is each harness's median over the closed periods,
null under three, and `projected` marks a period that ended before the oldest stored
reading, whose cut is worked out rather than read. `periods` also refuses a window whose
start is unknown.

Wherever an answer names a session it carries `harness`, `session_id`, `name`, `folder`,
`started` and `known`. The page server asks the sessions module for them once per answer,
for the sessions that answer sends. `name` is the name typed for the session in its
harness; a Codex or an OpenCode session has none, and a title the harness made up is not
one. `known` is true when the session's record was found. It is false when every root of
the harness was listed and none holds it: the record is gone, the session keeps its
figures, `folder` is the `cwd` the index stored and `started` the session's earliest
request in the index. It is null when the session was not looked for (its harness's root
could not be listed whole, the row has no session id, or the sessions module could not be
asked), and then `name` and `started` are null too. The id is there for the page's
addresses and requests; the page shows a session by its name, or by its folder and start.

The page reads the index as it is: no view runs a pass, so none waits on the index's lock.
`Read new sessions` (and `Read again` and `Read sessions now`) runs one in the page server,
which the page also asks for when it opens and the last pass is over 10 minutes old. With
no index yet, or one an older usage wrote, the page says to run `moxi usage index`, and it
builds or migrates nothing itself. Days are the page server's days in the shown zone, or UTC when
asked. The page only reads and shows; it changes no setting and runs no command but the
pass.

### Sessions' context on Home

usage's `session-facts` component (`home_as: "facts"`, `about: "session"`, `order` 40)
tells Home how full each recent session's context is. It draws nothing. It sends what
ui's `docs/home.md` asks of a facts component, a `moxi-home-facts` event: one fact for
each session with a request in the last 24 hours (`/api/sessions`, the 500 started last),
keyed by the session's claim, `<harness>/<session id>`, with the figure `context`: the
newest request's whole prompt in tokens over its window, and the session's own 1x
restart-point mark as its `tick`; after it `context 1.5x` and `context 2x`, the tokens at
the session's 1.5x and 2x marks, each only when that mark has a number above 0. The marks
are not multiples of each other (each is worked out on its own), so the 2x mark is not
twice the 1x mark in tokens:

```json
{"facts": [{"key": "claude/<session id>",
            "figures": [{"label": "context", "value": 82000, "max": 200000, "tick": 120000},
                        {"label": "context 1.5x", "value": 150000},
                        {"label": "context 2x", "value": 172000}]}]}
```

A session whose context or window is not known has no fact, never a 0, and one with no
1x mark has no `tick`. usage names no limit: where a session's own limit sits is the
launcher's to say. The component reads only usage's own `/api/sessions`: when it is placed
and every minute, and nothing while the page is hidden. A read that fails or is refused
reports null, and the rows draw as they do without usage. On the phone it reads nothing
and reports nothing, since that route is not the gateway's.

## In the Claude apps

With its `connector` extra (`moxi install usage --with connector`), usage gives the
connector, Moxi's MCP door for the Claude apps, one tool: `refresh_usage`. Ask Claude how your usage stands, in text chat or voice mode, and it
answers from usage's own records on this machine:

- each plan window of Claude, Codex, Muse, Grok and Antigravity, as
  `moxi usage limits --no-pull` shows it: the percent used, when it resets, when it fills
  at the recent rate if that comes first, and when those figures were last reported. A
  reading over 10 minutes old is marked stale, and a window that has reset since its
  reading says so;
- today's estimated cost at API prices, as the `daily` report gives it, with the day's
  bounds, whether every model in it was priced, and how long ago the index behind it was
  brought up to date. When the index's last pass is over 10 minutes old, the tool first
  runs usage's index pass, as the Usage page does, from this machine's harness files only.
  The pass runs in one child process the tool starts from the connector's own Python
  and waits for, with no worker processes, so none of the pass's memory stays in the
  connector. It is cut off 12 seconds after the call began, and a child still running
  2 seconds after that is ended: a cut pass keeps what it read, and the answer says
  today's figure may be short. When another pass is already running, in the Usage page,
  `moxi usage index` or another call, the tool doesn't wait for it: it reads the index as
  it is and says so. There is no pass when there is no index yet or an older usage wrote
  it; `moxi usage index` builds or brings it up;
- the three sessions that cost most today, as the `sessions` report gives them: each
  one's harness, id, cost, requests, first and last request today, name and the last part
  of its folder. The name and folder go through secrets' chat redaction, as
  `list_sessions` sends them: a path in a name and the folder are cut to their last part.
  A session the index holds with no session id, or with an id other than 1 to 64 letters,
  digits, `_` and `-`, is left out.

Claude windows come from stored Claude Code session reports or direct answers. Use
since the last reading, including this chat's use, isn't counted. The structured answer
gives every time in UTC and names the time zone at its top level: `zone`, the IANA name of the zone every Moxi time
is shown in (the core's `time.zone`, this machine's own by default), such as
`America/Chicago`, and `utc_offset`, now's offset there, as `-06:00`. `own_zone`
says whether the caller used that default, and `history_days` carries the configured
limits history. Where the machine names no zone, `zone` is the name the system gives its
own (such as `CST`). Each time and day the text shows has a field beside it whose name
ends in `_shown` (`resets_at_shown`, `full_at_shown`, `read_at_shown`, `day_shown`): the
time in the answer's zone, in the clock of the core's `time.clock`, in the shared forms
(`9:35 PM` today, `Fri May 15 11:00` another day). They are written when the answer is
built. The text is rendered from this structured answer alone: it reads no clock,
setting or machine zone. The day is the answer's zone's day.

What a call writes: like the Home row and `moxi usage limits --no-pull`, it opens the
limits readings store (creating it on first use), copies in the readings the newest Codex
rollout holds that the store lacks, and prunes readings past `limits.history_days` once an
hour. When the pass above runs, it writes the token index, as opening the Usage page
does. These are usage's own records of files already on the machine. It never asks Codex
for a new reading and starts no harness, app-server or network request: the one process
it starts is the pass's own child above, which reads this machine's files only, so it
reaches nothing off the machine.

What it sends: numbers, times, fixed words, the time zone's name, a limit's id (1 to 32
lowercase letters, digits and underscores, else `other`), session ids, and the redacted
session names and folders above. No reason text, exception, full path or model id from
usage's records goes out, and the connector's own scrub still runs over the answer. The
redaction is opened for each call: when secrets can't redact, the session rows are left
out (`sessions_off` is `redaction-off`, and the text says so and that `moxi doctor
secrets` says why) and the rest of the answer still goes out. The `connector` extra brings
usage's `secrets` extra, which installs secrets with its `personal-data` set for this.
When usage's config can't be read, the tool refuses and says to run `moxi doctor usage`.
`moxi connector status` shows usage's two rows, `limits` (each harness's newest reading)
and `index` (the last pass); neither writes a file. The connector's `docs/security.md`
covers the door itself.

## Stores and the doctor

usage keeps its files in Moxi's roots (see "Where its files live"), each made by its first
write and readable only by you: the token index `STATE/usage/index.db` and the lock a pass holds on it,
`STATE/usage/index.lock`, the limits readings and passive job observations in
`STATE/usage/readings.db` (raw limits kept 8 days and ended job observations 90 days), the model
snapshot `DATA/usage/models-snapshot.json`, and the fired warn-at marks
`STATE/usage/marks/` (each session's file also keeps its waiting lines and the models it
was told have estimated marks), the worker ceiling's markers `STATE/usage/ceiling/`, and notice
firings `STATE/usage/notices.json` (kept 8 days).
`moxi paths usage` lists them all. An older usage kept a measure of past sessions in
`STATE/usage/restart-point.json`; nothing reads or writes it now, you may delete it, and
`moxi uninstall --purge` still removes it.

`moxi doctor usage` checks each store and adds usage's own rows; only `marks` deletes:

- `store`: the canonical usage state directory and whether the launcher queue last
  observed the same one.
- `models.snapshot`: the model table in effect is older than `prices.max_age_days` (120),
  or a snapshot on disk can't be read; the fix is `moxi usage prices update`.
- `models.unpriced`: each model the index saw in the last 30 days with no price, no
  cache-read price of its row's own or no window, looked up with its provider. A model
  whose marks would be estimates says what they would go by (`marks estimated from
  claude-opus-5-5`, or `from standing ratios`); the row says what each lack does to a
  cost, and once how the real numbers get in, with `moxi usage prices update` as its fix,
  or `moxi config usage` when the fetched table is of today or yesterday and the words
  name the `[[model]]` row to add. A model with an input price of 0 is priced, and left
  out.
- `index`: the last pass and the counts; a warning for an offline archive lane, held rows
  (each lane's reasons) or a last pass more than 7 days old.
- `codex.imports`: a warning when the last pass couldn't read Codex's imports file, or
  counted rollouts whose only import mark is the desktop app's originator.
- `marks`: deletes marks files older than `marks.max_age_days` (7) and the worker
  ceiling's agent markers older than `ceiling.max_age_days` (7), and counts them; of the
  kept files, counts the sessions with a safety limit stamped, those whose size can't be
  read and those on an assumed window; a warning when the worker ceiling is on but a
  threshold is 0, so it allows every call.
- `turns`: off when turns is absent. Claude session limit reports, Codex limits from the
  app-server, the warn-at mark, the worker ceiling and the stop need it. When turns is
  installed, the row lists the events and guards usage registers.
- `notices`: off with the timer; otherwise warns when comms is absent, the cache module
  is absent and a cold session may be woken, a send was refused, a firing has no outcome,
  or a configured row names a window outside its harness reader.
- `windows`: each main window a reader gives, and whether the readings store has read it
  within `limits.history_days`. It is ok whichever have been read, and with no store
  yet, since a harness you don't run or a window your account never reports is no
  fault. A warning only when the config or the store cannot be read. It does not create
  the store.
- `points`: how many accounts have complete plans and a usage reader, and the attributed
  token and window evidence each window's rate has. Collecting evidence is not a fault.

A row whose fix is `moxi usage index` or `moxi usage prices update`, read where that
command would be refused (an agent whose launch sets `usage_cli` to `off` or `own`, or
whose turns guard refuses it), names the user instead: `the user runs moxi usage index
at their own terminal`. The `index` row's words with no index yet do the same, and so
do usage's other texts that name one of the two: a report's note with no index or an
older one, the usage points' older index, and a snapshot that can't be read.

## From Python

```python
from moxi_usage import api

facts = api.model_facts("claude-opus-5-5", at=request_time)
facts.input, facts.cache_read, facts.window   # numbers, or api.UNKNOWN
facts.provenance.as_dict()
api.context_window("claude-opus-5-5[1m]", reported=None)
api.models()                                   # every row, with provenance

now = api.limits()                             # api.limits(harness="codex", pull=False)
for row in now.rows:
    row.label, row.state, row.used_percent, row.resets_at   # api.UNKNOWN when not read
    row.age_s, row.seen_at                     # age from the last report of the figures
    row.full_at                                # None when there is no projection

account = api.account_home("claude", "backup")  # interface 12, for an optional launcher
account.variable, account.value, account.source_root
api.state_home()                               # this process's canonical usage store

report = api.report("daily", since="2026-10-01", tz="UTC")
for row in report.rows:
    row["day"], row["model"], row["tokens"], row["cost"]   # cost may be api.UNKNOWN
report.unpriced_models, report.total["unknown_rows"]

ctx = api.context(session_id)                  # api.context(sid, agent_id="a...")
state = api.mark(session_id)                   # MarkState: purposes, tokens, agents
ctx.tokens, ctx.window, ctx.percent, ctx.text()
status = api.report("status", fresh=False)    # the index itself, one row per lane

# interface 2: modules.load("usage", interface=2)
row.opened                                     # when the window started, or None
api.report("daily", folder="/work/app")        # the sessions run in one folder
api.report("projects", by="folder")            # by folder alone, whatever the project
api.report("terms").total["saving"]            # what caching saved, or None

# interface 4: modules.load("usage", interface=4)
found = api.session_restart_point(session_id)  # agent_id="a...", harness="claude"
found.point.marks["2x"].tokens                 # None when unavailable, with its reason
found.as_dict()                                # what `restart-point SESSION --json` prints

# interface 5: modules.load("usage", interface=5)
api.readings("codex", "codex", 300)            # a window's period and paces, or None
api.per_percent("codex", "codex", 300)         # what a point of it cost here, or None
api.periods("codex", "codex", 300, count=13)   # its last periods, or None
api.session_resume(session_id)                 # Resume: dollars, write, model, reason

# interface 6: modules.load("usage", interface=6)
answer = api.room("codex", {"marks": [{"window": "5h", "percent": 90}],
                            "wrap_marks": [{"window": "5h", "percent": 92}]})
answer.has_room, answer.reason, answer.room_at, answer.wrap, answer.why
api.windows("claude")                         # ("5h", "7d"); () with no reader
api.check_rule("claude", {"marks": [{"window": "5h", "percent": 90}]})

# interface 7: modules.load("usage", interface=7)
api.STATE_HOME_ENV                            # "MOXI_USAGE_STATE_HOME"

# interface 8: modules.load("usage", interface=8)
roots = {"claude": "/profiles/work/projects"}
api.context(session_id, session_roots=roots)
api.mark(session_id, session_roots=roots)
api.session_restart_point(session_id, session_roots=roots)

# interface 9: modules.load("usage", interface=9)
purposes = api.fired_purposes(session_id, harness="claude")
purposes.purpose("notice").fired_at
purposes.purpose("queue-stop").fired_at
api.session_readers()                         # all six session harnesses
api.STOP_HANDOFF_ENV, api.STOP_WAY_OUT_ENV, api.QUEUE_STOP_WAY_OUT

# interface 10: modules.load("usage", interface=10)
found = api.report("skills", tz="UTC")         # the last 30 days of skill loads
api.skills_answer(found)                       # {tz, days, rows, sessions, harnesses, ...}

# interface 11: modules.load("usage", interface=11)
api.STOP_ROOT_ENV                              # "MOXI_USAGE_STOP_ROOT"
api.hand_in(session_id, harness="codex")
api.stop_state(session_id, harness="codex")

# interface 12: modules.load("usage", interface=12)
account = api.account_home("claude", "backup")  # AccountHome; ACCOUNT_ENV names its stamp
start = api.begin_job(run_id, entry, "claude", account.usage_account_id, work, model,
                      started_at)
api.finish_job(start, ended_at, "done", session_id)  # JobResult
api.room("claude", rule, usage_account=account.usage_account_id)

# interface 13: modules.load("usage", interface=13)
api.STOP_AT_COMMIT_ENV                         # "MOXI_USAGE_STOP_AT_COMMIT"

# interface 16: modules.load("usage", interface=16)
api.CLI_ENV                                    # "MOXI_USAGE_CLI", the launch's usage_cli
api.CLI_OFF, api.CLI_OWN, api.CLI_ALL          # "off", "own", "all"

# interface 17: modules.load("usage", interface=17)
child_env = {**os.environ, "CODEX_HOME": str(Path.home() / ".codex-spare")}
api.observed_account("codex", launch_env=child_env)  # AccountHome, or None

# interface 18: modules.load("usage", interface=18)
for told in api.session_estimates(session_id):   # harness="claude"
    told.model, told.row, told.provider, told.at, told.words

# interface 19: modules.load("usage", interface=19)
api.usage_points(fresh=False, pull=False)      # used and left points, burn, fill
api.job_usage_points(rows=[{"model": "example-model", "input": 12000,
                            "cache_read": 10000, "cache_write": 800,
                            "cache_write_1h": 0, "output": 200}])  # its cost per window
api.usage_point_jobs(work="check")             # work profiles by label and harness

# interface 20: modules.load("usage", interface=20)
api.is_mark("30%"), api.is_mark("2x")          # True, True
api.is_mark("95%"), api.is_mark("3x")          # False, False

# interface 22: modules.load("usage", interface=22)
api.fetch_unknown_prices(["claude-opus-5-9"])  # PriceFetch: state, tried, priced, lacking

# interface 23: modules.load("usage", interface=23)
api.open_group("example/work-1", opened_at)    # GroupOpening
api.begin_job(run_id, entry, "claude", account.usage_account_id, work, model, started_at,
              group="example/work-1", part="build")
api.label_run(other_run_id, "example/work-1", "check")  # RunLabel, or None: no record
api.close_group("example/work-1", closed_at)   # outcome=api.GROUP_FINISHED, missing_runs=0
api.group_usage_points("example/work-1")       # GroupUsagePoints: whole, parts, runs

# interface 24: modules.load("usage", interface=24)
api.guess_group("example/work-2", "example", opened_at=opened_at,
                parts=("build", "builder/build"))
api.save_result("example/work-2", cloud_checks=0)   # GroupRecord, once it has closed
api.usual_ranges("example", parts=("build", "builder/build"))  # UsualRanges
api.held(api.group_records("example/work-2")[-1])   # Held: inside, above, below, ...
api.usage_record("example")                    # UsageRecord: entries, judged, share
```

usage offers interfaces 1 to 24. Interface 2 is interface 1 plus those four: a limits
row's `opened`, `report`'s `folder` filter, the `projects` report by folder, and `saving`
on a `terms` total. Interface 3 adds the multiple marks (`<k>x`, read by `cost_multiple`)
and the stop's stamp names. Interface 4 adds `session_restart_point`, a session's own
restart point. Interface 5 is interface 4 plus the page's reads: `readings`,
`per_percent`, `periods` and `session_resume`, each answering as its route does.
Interface 6 is interface 5 plus the room answer: `room`, `rule`, `check_rule`, `windows`,
and the types `Room`, `WindowRoom`, `Rule`, `LimitMark` and `RuleError`.
Interface 7 is interface 6 plus `STATE_HOME_ENV`, the name that moves usage's state
root. Interface 8 lets `context`, `mark`, and `session_restart_point` take
`session_roots`, a mapping from harness name to transcript root. This lets a caller read
a session under the profile recorded by its launch instead of the caller's current
profile.
Interface 9 adds the exact queue hand-off and stop-purpose stamp names,
`session_readers`, and `fired_purposes`, which reads the notice and queue-stop
timestamps independently.
Interface 10 adds the `skills` report kind and `skills_answer`, its answer as
one object (see Skill loads).
Interface 11 adds the stop's hand-in: `STOP_ROOT_ENV`, the stamp of the round folder a
stopped session may write in, `hand_in` (`HandIn`, `HandInStep`) and `stop_state`
(`StopState`), each described under The stop.
Interface 12 adds the passive job-observation protocol and the launcher account contract:
`begin_job`, `finish_job`, `JobStart`, `JobResult`, `account_home`, `state_home`,
`AccountHome`, `ACCOUNT_ENV`, and `usage_account` on `limits` and `room`.
Interface 13 adds `STOP_AT_COMMIT_ENV`, the stamp of the commit switch (see The stop).
Interface 14 adds usage points: `usage_points`, `job_usage_points`, `usage_point_jobs`
and their result types.
Interface 15 adds the sign-in reads: `signin_state`, `signin_states` and `SigninResult`.
Interface 16 adds `CLI_ENV`, the name of the launch's `usage_cli` level stamp, and its
three words `CLI_OFF`, `CLI_OWN` and `CLI_ALL` (see Who may run it).
Interface 17 is interface 15 plus `observed_account`, the account a launch's own
sessions root belongs to (see Accounts and queued jobs).
Interface 18 adds `session_estimates`, the models a session was told have estimated
marks, oldest first, from its marks file, each a `SessionEstimate` (see The warn-at mark);
a model the table prices now is left out.
Interface 19 gives usage points their present shape (see Usage points): a point is one
percent of one account's window and a job's cost its priced requests times the window's
rate. `job_usage_points` takes a job's request `rows` (token classes by the index's names,
exact model, provider, tier and speed); the results carry used and left points, burn,
fill, `PointBounds` costs per window (`WindowCost`, `ProfileCost`) and the rate's
`Calibration`. Interface 14's fixed token bundle, its constants, its class rates and
`NormalizedTokenVector` are retired: what 14 added has 19's shape under 14 and 15 too,
and nothing outside usage loaded them.
Interface 20 adds `is_mark`, the one test of a warning mark: one of `MARKS` or a percent
mark `<n>%` of the context window (see The warn-at mark). `MARKS` stays the three named
marks.
Interface 21 adds the safety limit on context: `SAFETY_AT_ENV`, the name of the launcher's
stamp, `safety_limit_percent` and `session_safety` with its `SessionSafety` (see The
warn-at mark).
Interface 22 adds `fetch_unknown_prices` and its `PriceFetch`: with `prices.fetch_unknown`
on, the price table fetched for models it lacks, at most once a day per model (see
Commands). Its `state` is `off`, `nothing`, `not-due`, `busy`, `fetched`, `failed` or
`refused`; `text()` says it in one line.
Interface 23 is interface 19 plus the labels of runs and their groups (see Usage points):
`group` and `part` on `begin_job`, `label_run` with its `RunLabel`, `open_group`,
`close_group` and `group_openings` with `GroupOpening`, `GROUP_FINISHED` and
`GROUP_DROPPED`, and `group_usage_points` with `GroupUsagePoints`, `GroupPartPoints` and
`GroupRun`.
Interface 24 is interface 23 plus the guesses and results of openings (see Usual ranges,
guesses and the record): `save_guess`, `save_result`, `guess_group`, `group_records`,
`repo_records`, `usual_ranges`, `held` with `HELD_STATES`, `week_rates`, `week_figures`,
`range_figures` and `usage_record`, with `GroupRecord`, `GroupGuess`, `GroupResult`,
`UsualRange`, `UsualRanges`, `Held`, `WeekRate`, `WeekFigure`, `RecordEntry` and
`UsageRecord`.
Interface 1's `threshold(model, mark, population)` and `restart_point()`
answered from the measure of past sessions, which is retired: `threshold` is always
unavailable with that reason, and `restart_point()` has no measure and no rows. A module
that needs one of the later additions loads usage with that interface.

Every result has `as_dict()` for JSON: an unknown fact is left out and named in the
object's `"unknown"` list.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-usage-v0.2.4/packages/usage/LICENSE).

The shipped model table, `data/models.json`, is derived from LiteLLM's
`model_prices_and_context_window.json` (MIT, Copyright (c) 2023 Berri AI). LiteLLM's
license notice ships beside it as
[`data/LICENSE-litellm`](https://github.com/CodeManEthan/moxi/blob/moxi-usage-v0.2.4/packages/usage/src/moxi_usage/data/LICENSE-litellm),
in the wheel and the source distribution.
