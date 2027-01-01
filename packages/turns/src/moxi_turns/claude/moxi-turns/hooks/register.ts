// moxi-turns, the runner: turns' Claude Code adapter in the session.
//
// It spawns the session's endpoint, reports the session's main-loop turns to it, puts in
// what it hands over (a submit, a steer, a /clear, /exit or /compact), and asks it at
// SessionStart, UserPromptSubmit and Stop. The runner reads no setting: its bounds are the
// constants below, and the endpoint's first line carries `stop_wait_ms`, `listen_wait_ms`
// and `prompt_wait_ms`.
//
// The endpoint command: `MOXI_TURNS_ENDPOINT` in the session's environment, which a launch
// through turns' launch additions sets; else the one `endpoint.json` beside this plugin
// names, which turns' setup writes for a user-scope install. A variable that is set but
// not an absolute path is no endpoint, and the file is not read for the command then. A
// read of the variable that throws counts as unset, so the file is read. The file is read
// at most once per module load, for the command and for the record's path (below).
//
// The system: the runner knows Windows by the form of `$.plugin.root`, a drive letter and
// a slash of either kind, or two backslashes first. An absolute command there takes that
// form; elsewhere it starts with `/`. One function judges both, the variable's and the
// file's. On Windows the runner names Claude Code's process to the endpoint
// (`--claude-pid`, the `CLAUDE_PID` of `$.process.hookEnv()`), waits up to 12 s for the
// first line where it waits 2 s elsewhere (a first start after an install took 8 s
// there), and settles a held report at the session's end (session.end, below). The first
// ready's text bound comes in the first line (`first_ready_wait_ms`, 6 s there).
//
// The internal leg (not the socket contract; it changes only with the package). The
// endpoint's half, moxi_turns.claude_leg, states it in full; the runner's part:
//
// Endpoint to runner: one JSON object per line on the child's stdout, by `op`:
//   hello    {op, leg: 6, mod_sock, stop_wait_ms, listen_wait_ms, first_ready_wait_ms,
//            prompt_wait_ms, endpoint_version, pid, stop_after_clear, guards, guards_ok,
//            stand_in, after_tool_wait_ms, floors, after_tool_io}
//            the first line. Before it the runner sends nothing, and it sends nothing to an
//            endpoint whose leg it does not speak. `stop_after_clear` false: after a clear
//            the runner stops no shell (each listed one is left, `not-stopped-after-clear`).
//            `guards` is the guard table (below); `floors` the after-tool rows, and
//            `after_tool_io` the tools whose input and result the after-tool ask carries
//            (below).
//            A headless session's endpoint (`--headless`) sends the same lines; its
//            table never holds question mode.
//   guards   {op, table, guards_ok, stand_in}   the guard table again, at each ready; it
//            replaces the one held
//   floors   {op, rows}    every after-tool row's floor, at each change, including
//            WAKE_FLOOR_ROW at 0 while hidden wake items wait and OLD_CODE_FLOOR_ROW
//            at 0 while the old-code line is owed; replaces the map
//   cancel   {op, request, turn_id}   end the running main-loop turn turn_id and no
//            other with $.turn.abort; sent only to a runner whose session report names
//            `cancel` (cancelTurn)
//   stream   {op, on}   whether a watch wants the reply stream (below); sent only to a
//            runner whose session report names `reply-stream`
//   failed   {op, leg, error}   the endpoint could not start: its only line
//   submit   {op, delivery, kind, text, nonce, note?}
//            opens the submit's window and calls $.prompt.submit with the line
//            `moxi-turns-window: <nonce>` first (entry, below); one window at a time.
//            `note` comes only on a held steer's submit: its text (the held note, below)
//   append   {op, delivery, text}             a steer: $.session.append, a user row
//   live     {op, ask}                        the live facts: answered on POST /live
//   agents   {op, ask}                        $.agent.list(): answered on POST /agents
//   recent   {op, ask, count}                 last turns: answered on POST /recent
//   reply    {op, ask}                        current turn's visible assistant text:
//                                             answered on POST /reply
//   command  {op, request, name: clear|exit|compact, stop_shells}
//            $.command.run, which the gate re-checks; with stop_shells, the shell stop
//            (below) around it
//   fork     {op, delivery, text}   a fork of the main loop with text as its task (the
//            fork, below)
//   fork.continue {op, delivery, agent_id, text}   the fork, which has answered, gets text
//            as its next round (the fork, below)
//   fork.cancel {op, delivery, agent_id}           stop a fork whose invocation ended
//
// Runner to endpoint: HTTP POST with a JSON body to `mod_sock`, answered with a JSON object.
//   /report  {seq, kind, ...} through one ordered queue, each sent once the one before it
//            landed; `seq` counts from 1 per runner load, in the order sent. Kinds:
//              session        {session_id, mod_version, transcript_path?, turn_id?, can}
//                             first, once the hello came; `transcript_path` and `turn_id`
//                             from the session record (below); `can` what the runner does
//                             beyond its leg (`RUNNER_CAN`)
//              turn.start     {turn_id, prompted}  prompted: the prompt the turn's list
//                             took is one this runner's UserPromptSubmit asked about
//              turn.uncarried {turn_id}  the turn the session report carried is not open:
//                             the record no longer held it at the re-check (below)
//              turn.complete  {turn_id, reason, is_aborted, answer, synthetic?,
//                             error_kind?, error?, resets_at?}  answer: the turn's
//                             final visible text; a synthetic error turn (no usage)
//                             carries the StopFailure kind and the stated reset
//              submit.close   {delivery, end, reason}  the submit settled: end is resolve,
//                             drop (reason: the gate's code, else `dropped`; `unsupported`
//                             when the gate is not loaded and nothing was submitted) or
//                             fail (reason: words). Sent whenever it settles, after a
//                             bound's report too. A held steer's submit that another
//                             request made needless closes `carried`, nothing submitted.
//              submit.bound   {delivery, reason}  the runner's bound (below)
//              append.done    {delivery}  $.session.append resolved without a deny
//              append.failed  {delivery, reason}
//              append.held    {delivery}  the steer went in, but its turn ended before
//                             any request carried it (the held note, below)
//              command.done   {request, state: ran|refused|failed, reason, new_session_id,
//                             shells?}  with stop_shells a `ran` carries
//                             shells: {stopped: [id], left: [{id, why}], complete}
//              fork.started   {delivery, agent_id}  the fork's spawn resolved, or a
//                             further round's text was delivered
//              fork.done      {delivery, answer, reason, is_aborted}  its task round's
//                             turn.complete; a checked fork waits for the returned
//                             endpoint decision
//              fork.released  {delivery}  the checked completion hook returned
//              fork.lost      {delivery, reason}  reason starts `denied` or `gone`
//              asks           {asks: [{ask, kind, title, detail: {kind, rawInput},
//                             agent_id, opened_at}]}  the whole set of open asks, each
//                             time it changes (the asks, below)
//              cancel.done    {request, state: cancelled|refused, reason}  a cancel
//                             line settled; refused: the turn is not the one held open,
//                             or $.turn.abort refused it (words)
//              relaunch.asked {session_id, origin, asked_at, expires_at, prompt_agent}
//                             the terminal's /relaunch request after the launcher permits it.
//   /ask/context {event: ready|prompt, source, session_id}  -> {context: string | null}
//                a ready adds `transcript_path` (the hook input's), `is_interactive`
//                (the non-interactive rule, below), and `late: true` for the late ready
//                (below); a prompt adds `text` (the hook input's `prompt`), `origin`
//                (below) and `opens`, true when no
//                main-loop turn is open as the hook runs (false: it joins the running turn).
//                With /relaunch registered, submitted_at gives the submission's epoch seconds.
//   /ask/stop    {turn_id, session_id, stop_hook_active, task_types, crons}
//                                                          -> {reason: string | null}
//   /live        {ask, agents, draft, box}                 -> {}  `agents` the list's
//                entries, {id, type, status, parentId?, teammateId?}, which the endpoint
//                judges and counts (agents null: unreadable); `box` the prompt box as
//                read, 'draft' or 'empty' (null: unreadable, and `draft` true)
//   /agents      {ask, entries}                            -> {}  each entry as the engine
//                gives it, {id, type, description, status, parentId?, teammateId?}; the
//                endpoint maps the states (entries null: unreadable)
//   /ask/guard   {call: {tool, tool_use_id, input, agentId, cwd?, prompts?}, guards: [id]}
//                -> {deny?, lines, broken}   a call judge entries cover (the guards, below);
//                at a permission ask {call: {tool, input, agentId, cwd, permission_mode,
//                transcript_path, prompts?}, guards: [id], step: 'ask'} -> {deny?}
//   /ask/after-tool {call: {tool, tool_use_id, agentId, is_error, tool_input?,
//                tool_response?, tool_io_dropped?}, rows: [id]}
//                -> {context: string | null}   after a call ran (after-tool, below)
//   /report/usage {usage}                                   -> {}  outside the queue (below)
//   /report/step {turn_id, text} | {turn_id, tool}          -> {}  outside the queue, in
//                order: the reply stream (below)
//   /hook-times  {samples: [{event, ms}]}                   -> {}  at most once a minute
//   /run-limit/refused {session_id}                         -> {}  the run-limit stand-in
//                refused a call after a table came, once a session; the endpoint marks
//                the session (the run-limit stand-in, below)
//   The gate asks on the same socket: /gate/entry {nonce, draft, agents} and
//   /gate/command {request, agents, draft} -> {verdict: pass} | {verdict: drop, reason,
//   text}; `draft` and `agents` are the gate's readings.
//
// The reply stream: `turn.step` is heard for every model request; each step's chunks pass
// on unchanged. While the endpoint's last `stream` line said on, a main-loop step of the
// open turn posts `/report/step`: its `text` chunks gathered for at most STEP_EVERY_MS,
// and, for each `tool` chunk, the text before it and then the tool's name. Thinking, a
// tool's input and a subagent's steps are never posted. The posts go one after another,
// each bounded as a report is, and one that fails is logged and the next still goes.
//
// Hook times: each hook handler times its own work, from entry to return less the time
// spent in `next` (the hooks behind it, and a tool's own run), and the samples go to
// /hook-times once a minute, outside the report queue. The doctor reports them.
//
// The internal leg rule: no hook waits on the endpoint longer than a bound this plugin's
// own timer keeps, and a request that misses its bound counts as unanswered. A reporting
// hook waits at most 1 s for its report; the Stop ask stop_wait_ms + 1 s; a ready's context
// ask listen_wait_ms + 1 s, but the first one of an endpoint's life that is not late
// first_ready_wait_ms + 1 s (listen_wait_ms when the line names none); a prompt's
// prompt_wait_ms + 1 s (the session's prompt bound, listen_wait_ms when the line names
// none); a ready waits at most 2 s for the first line (12 s on Windows).
//
// session.end, on Windows only: no signal reaches the endpoint there, so the runner posts
// `/report/session-end {reason}` at once, outside the queue, ahead of what it holds, and
// waits for its answer `{settled}` no longer than the hook's `next.budget` leaves (Claude
// Code's one short bound for every session.end hook). It skips `clear` and `resume`, after
// which the process goes on, and `unload`, after which the endpoint ends by itself. On
// Linux and macOS the endpoint's SIGTERM settles it, and the hook does nothing.
//
// The queue: a report made before the first line waits in the queue and is sent after the
// session report once the line comes; one whose hook stopped waiting (the 1 s) stays queued
// and is still sent, in order. A send that fails while the endpoint lives is tried again
// (5 tries, 100 ms apart, the same `seq`), then dropped and logged so the reports behind it
// still go; the endpoint reads the gap in `seq` and fails an open window rather than tie it. When
// the endpoint has ended the queue is dropped. A report the full queue drops gets no `seq`,
// so the endpoint sees no gap for it. After any dropped report, of any kind and for either
// cause, the runner queues `asks` with the whole set again once the next report lands.
//
// The asks: the runner keeps the set of open permission prompts and questions by one rule
// (`Asks` states it) over two things it hears, `classic.PermissionRequest` and Claude
// Code's state, which it hears through the pattern `session.*` under a `status` matcher,
// never by the name `session.state`: a Claude Code before that event refuses a module that
// names it, and there nothing is heard and nothing opens. A request is tied to a call in
// flight of the same tool and agent, by equal input first. The set is reported whole as
// `asks`; the endpoint opens what is new and closes what is gone, and closes them all at a
// gap in `seq`. Keeping the set never changes how a call or an ask is judged, and an
// error in it is logged and changes nothing else.
//
// The tie rule: each plugin submit has one window, which closes exactly once, at the
// first end the endpoint accepts: resolve (the submit resolved with its prompt entered),
// drop (it resolved `{ drop }`), fail (it rejected, or is still unsettled at the runner's
// bound while its prompt is not admitted, or the endpoint ended). The runner reports each
// main-loop turn.start inside its hook before the submit can resolve, and the settle after
// it, through the one queue; the endpoint ties. The endpoint alone decides the close, so
// the runner reports and decides nothing: a new `submit` line means the endpoint closed the
// last window, and the last submit, if still pending, reports its settle when it comes.
// The bound: a submit still pending after 5 s with no main-loop turn open is reported once
// (`submit.bound`). The time counts only while no turn is open: from the call when idle,
// stopped at each turn.start, started again from zero at each turn.complete. While turns'
// own entry hook for the prompt runs (UserPromptSubmit, which asks the listeners), the
// bound is raised by that ask's own bound.
//
// The entry rule: a runner prompt enters only as the prompt of the window now open,
// admitted once by the endpoint. The runner puts the window nonce on the prompt's first
// line and keeps the endpoint's mod.sock path in $.state (`endpoint`), written at the
// first line, at every ready (a /clear empties $.state) and before each submit. The
// gate (moxi-turns-gate) asks the endpoint for every runner prompt, takes the nonce line
// off on a pass and drops everything else. The gate is required: without it in
// $.command.list() the runner submits nothing, and the submit closes as `unsupported`.
//
// The shell stop (a command's stop_shells): the runner stops the session's Bash background
// shells and Monitors, never subagents, teammates or workflows. The mod API has no list
// call for background tasks, so the runner keeps the latest `background_tasks` from every
// classic.Stop and classic.SubagentStop input it sees (an agent's and a headless one's
// too), the entries of type `shell` or `monitor`. Before the run it asks
// `$.tool.check` for a `TaskStop` of each; any answer but `allow` reports `refused`
// `unsupported` and nothing runs. Once `$.command.run` has returned without the gate's
// withdrawal, it calls `TaskStop` for each within 10 s and reports what it stopped and
// what it left (`timeout`, `denied`, or the harness's words); an entry the call says had
// already ended goes in neither list.
//
// The list rule: the runner vouches for its list only when nothing that could start a
// shell has run since the harness gave it. A shell or Monitor starts from a tool call, or
// from a command the person runs with `!` and moves to the background. A `tool.call` hook
// keeps the calls in flight across every loop, by `tool_use_id`, and marks the list at
// each call's start and end. A `!` command raises no tool call, only its rows
// (`session.append`, door `command`), so every such row marks the list too, but for the
// rows of the runner's own command run, unless one is a `!` command's. A Stop or
// SubagentStop carrying `background_tasks`, seen with no call in flight, replaces the list
// and clears the mark. A reload starts with no list and the mark set. The mark is read as
// the stop begins, after the command took effect, and the runner's own `TaskStop` calls
// set nothing. With the mark set the report has `complete` false and the one unnamed entry
// `{id: null, why: "unlisted"}`, so a list turns cannot vouch for never reads as empty.
// A turn's abort drops the main loop's calls from the count (their tools are stopped);
// a call whose hook never returns keeps the mark set, which errs to `complete` false.
//
// The session record: what the runner keeps of the session across a reload of this
// module, in $.state (`session`), which outlives the reload (a reload raises no
// SessionStart and so no ready). It is one object per session, `{session_id, ...fields}`:
// each writer replaces only its own fields (`keepInSession`, compare-and-set), and a write
// for another session id starts the record over, so nothing of an old session carries
// into a new one. A /clear empties $.state until the clear's own ready writes it again.
// Its fields:
//   transcript_path   the last ready's, written at each ready that names one
//   turn_id           the open main-loop turn's id, or null: written at its turn.start
//                     beside the report (queued first), cleared at its turn.complete before anything
//                     else, and written again by a ready inside the turn
// At the first line the runner reads it once (`keptSession`); when its session id is
// `$.session.id()`, the session report carries its `transcript_path`, so a new endpoint
// can judge the session's subagents without waiting for a ready. A read that fails, or a
// record of another session, adds nothing.
//
// The carry: when that record holds a `turn_id` and this load has seen no turn.start, the
// turn was open when the module was loaded again. The runner takes it as its open turn and
// the session report carries `turn_id`. `CARRY_RECHECK_MS` later it reads the record once
// more; when its open turn is still the carried one and the record no longer holds that
// id (an older copy's clear landed after the read), it drops the turn and reports
// `turn.uncarried`. The endpoint takes a carried turn as unconfirmed and ends it by its
// own rules too.
//
// The non-interactive rule: a session is headless only when Claude Code's own
// session.start says nobody is at the prompt (`isInteractive` false). The runner decides
// at its first session.start and keeps that for the module load; until then the session
// is not headless. A missing or non-boolean `isInteractive` counts as interactive, with one
// log line naming what it carried. The runner also keeps `isInteractive` as it came, any
// value, and each ready ask from then on carries it as `is_interactive`, the late ready
// included; a session.start that carried none leaves the field out. A headless run spawns
// the full endpoint with `--headless` after the command and runs every hook as an
// interactive session does: its listeners, its Stop and a reporting child's check run.
// Only nobody is there to answer a question: its table never holds question mode, and a
// call the pre-table rule refuses waits for the endpoint's first line (the guards, below).
// A main classic.SessionStart that runs before the decision holds for it, at most 1 s. The
// hold ends in one step: decided (the decision came first) or ran out (the bound came
// first, and that step records the SessionStart's source, session id and transcript path
// as missed). After a decided hold SessionStart goes on as on any start: it spawns if need
// be, waits for the first line and makes the ready ask. A hold that
// ran out passes with no context, whatever the decision is by then. A subagent's
// SessionStart never holds.
// The switch at the hold's entry (`SDK_SKIPS_HOLD`, on): before it holds, SessionStart
// reads `CLAUDE_CODE_ENTRYPOINT` with `$.env.get`; when it starts with `sdk-` (a print or
// SDK start, for which Claude Code raises session.start only after SessionStart settles),
// the hold ends at once as ran out, by the same step and with no timer, and the runner
// logs the value. A read that throws, or no value, holds. The decision never reads the
// variable: an interactive session that inherited `sdk-cli` takes the late ready.
// The ordering rule: exactly one ready ask for each main SessionStart before the decision.
// The hold's end and the decision each run in one step with no await, and the decision
// takes `missed` in its step: if the hold ran out first, session.start makes the ready (the
// late ready); if the decision came first, SessionStart makes it, headless or not.
// The late ready: session.start, once it has spawned the endpoint, makes the missed
// SessionStart's ready with that SessionStart's facts and checks (no wait and no ask once
// the endpoint has ended, at most 2 s for the first line, 12 s on Windows) before calling `next`. Its ask
// carries `late: true`, so the endpoint keeps a reporting child's duty line for the first
// prompt's context. The rest of the answer's context has nowhere to go; the runner drops
// it and logs that it did.
//
// The guards: the runner matches every tool call against the table the endpoint sent, in
// its own process, and only a call a judge entry covers leaves it. An entry is
//   {id, calls: [pattern], who: any|main|agents, match: {field: regex} | null,
//    match_flags: ""|"i", judge, deny, wants: ["prompts"]?, on_error: allow|deny,
//    deadline_ms, step: call|ask, log_only: true?}
// A `call` entry is matched at each tool call (`tool.call`), an `ask` entry at each
// permission ask (`classic.PermissionRequest`, which fires only when Claude Code would put
// the call to a person), and never the other way.
// An entry covers a call when a pattern matches the whole tool name (`*` any run of
// characters, every other character only itself), `who` takes the loop (an absent or empty
// `agentId` is the main loop), and every `match` regex finds its input field, which must be
// a string. A field named `*` instead finds a matching string at any depth of the input,
// through object values and array items. The regexes compile with no flags but `i`, never
// `u`. The engines differ on a few points no shared case can hold: JavaScript's `.` also
// stops at `\r`, U+2028 and U+2029, its `\s` takes Unicode spaces, and its `$` does not
// match before a final newline.
// For each call, in table order:
//   1. nothing covers it: `next(e)` at once, with no trip;
//   2. a data-only entry (no judge) covers it: refused with its `deny`, and `next` is
//      never called;
//   3. else one POST /ask/guard naming the covering judge entries, bounded by the largest
//      of their `deadline_ms` plus 1 s. The call carries `cwd`, the directory it runs in:
//      `$.session.cwd()` read inside this hook, so a subagent's call carries the
//      subagent's own. It is read only here, inside the bound; a read that rejects or
//      gives no string sends the ask with no `cwd`, and the endpoint judges against the
//      launch directory. A `deny` in the answer refuses; else the tool runs and `lines`,
//      then `broken`, go into the result's `context`, which the model reads after the
//      tool's result.
//   A trip that fails or misses its bound breaks each entry it named: the call is refused
//   with "turns could not check this call with guard <id> (<why>)" when one of them
//   declared `on_error` deny, else it runs with one line per entry, "[turns] guard <id>
//   could not check this call (<why>); it ran unchecked.". An entry whose `match` does not
//   compile here breaks each call its patterns and `who` take, the same way. An entry with
//   `log_only` true gets no such line: the runner logs the break instead, and its
//   `on_error` deny still refuses.
// The trip is timed as the hook-time event `guard`, and the tool.call event's own time
// leaves it out. The runner's own tool calls (its TaskStop) are never matched. The hook's
// catch makes no trip, since it gets 1 s: it refuses "turns could not check this call"
// when `next` was not called and a covering entry declared `on_error` deny, else it
// passes the call on.
// No table yet: until the endpoint has sent a table made from a config that reads (on the
// hello or a `guards` line; a line with `guards_ok` false brings none, and one with no
// `guards_ok` counts as true) the runner can't ask a guard, so it refuses at once, with no
// trip, what a guard could have refused:
//   - every `AskUserQuestion` call, a subagent's too, with "turns' guards aren't loaded, so
//     question mode can't check this call; ask in prose", whatever the record says, except
//     in a headless session, where question mode is off;
//   - a subagent's `Agent` or `Task` call (no-nested-agents), when the record says
//     `no_nested_agents` or there is no record;
//   - a `Bash` call whose `command` matches REMOVAL_MATCH, the removal guard's pre-filter,
//     when the record says `removal` or there is no record;
//   - at the ask step, a permission ask in `bypassPermissions` mode, except `ExitPlanMode`
//     and `EnterPlanMode`, when the record says `ask_step` or there is no record: nobody
//     is there to answer it.
// Each refusal's reason says the guard table or the guard didn't load and what to do; each
// is logged, and the catches refuse the same way. Every other call and ask goes to the
// table the runner holds, if any, else passes with no trip. In a headless session a call
// or ask these rules refuse first waits for the endpoint's first line, at most 2 s, 12 s on Windows (none
// once the endpoint has ended or has no command), and is decided again once it comes. A
// table that came stays when the endpoint ends; a headless session never holds question
// mode's entry, even from an endpoint that sends it.
// The tool-list stand-in: in a session whose launch stamped `MOXI_TURNS_TOOLS` (read once
// with the record, at the first session.start; a read that throws counts as unset), every
// tool call is refused with the tool-list refusal while no table has come, while the
// table holds no `turns.tool-list` entry, and while the line's `stand_in` names
// `tool_list`, before every other rule: the list fails closed.
// The run-limit stand-in: in a session whose launch stamped `MOXI_TURNS_RUN_LIMIT` (read
// once beside `MOXI_TURNS_TOOLS`), every tool call other than a reporting child's listed
// safely quoted `moxi turns report` command is refused with `NO_RUN_LIMIT_DENY` while no
// table has come, while the table holds no `turns.run-limit` entry, and while the line's
// `stand_in` names `run_limit`: the run limit fails closed. Such a refusal after a table
// came is posted to /run-limit/refused once a session, outside the report queue.
// The stand-ins: while the runner holds a table made from a config that reads, it refuses
// by the same rules, with the same reasons, the calls of each fact the line's `stand_in`
// names (`removal`, `no_nested_agents`, `ask_step`: a guard that is on didn't load), before
// the table decides.
// The record (`guards-seen.json`, the endpoint's file; the runner writes nothing): the
// facts of the last table any endpoint handed over, `removal`, `no_nested_agents` and
// `ask_step`. Its path is `MOXI_TURNS_GUARDS_SEEN` in the session's environment (a read
// that throws, or an empty value, counts as unset), else `guards_seen` in
// `endpoint.json`. It is read once per module load, at the first session.start. Until
// that read ends, and when the record is missing,
// unreadable, not JSON or lacks one of the three facts as a boolean, there is no record.
//
// The ask step: at `classic.PermissionRequest` the runner matches the `ask` entries
// against the hook input's `tool_name`, `tool_input` and `agent_id`, the same way. Nothing
// covering: `next(e)` at once, no trip, and Claude Code asks the person. A covering
// data-only entry: the answer `{decision: {behavior: 'deny', message: <its deny>}}`.
// Else one POST /ask/guard with `step: 'ask'` and a call of `{tool, input, agentId, cwd,
// permission_mode, transcript_path}` from the hook input, bounded as at a tool call; a
// `deny` in the answer becomes the deny decision, and anything else passes the ask on. A
// trip that fails or misses its bound denies with the break text when a named entry
// declared `on_error` deny, else passes the ask on. The runner never approves an ask. The
// catch refuses as the tool call's does. The hook-time event is `ask`; its trip is timed
// as `guard`.
//
// The prompt list: the prompts of the main turn now running, sent on an ask only when a
// named entry `wants` prompts. A prompt counts in a main turn only when the runner can tie
// it to that turn; one it can't tie counts in no turn, so a list comes out short, never
// long, and a guard reading it fails closed. The `prompt.submit` hook records each prompt
// (not one with `isMeta`) as its origin's kind, its text and its `turnId`, in a waiting set,
// then calls `next(e)`:
//   1. a prompt whose `turnId` is the running main turn's also joins that turn's list;
//   2. when `next(e)` resolves with the prompt entered, one with a `turnId` takes the text
//      that entered (a hook beneath may have rewritten it) and keeps waiting, since typed
//      during a turn's last model step it opens the next turn; one without leaves the
//      waiting set, since any turn it opened started inside its `next(e)`. A drop or a
//      rejection takes the prompt out of the waiting set and the list;
//   3. at each main `turn.start` the list becomes the waiting prompt whose text equals the
//      turn's (two such: the one whose `next(e)` is still in flight, then the latest);
//      else the latest waiting prompt without a `turnId`, all of which are in flight; else
//      nothing. While one of the runner's own submits is in flight, only a text match ties,
//      since the turn may be the runner's own, whose prompt this hook never sees. Then the
//      waiting set is emptied;
//   4. a subagent's or teammate's turn touches none of it.
// The list is never cleared at a turn's end; the next main `turn.start` replaces it.
//
// After-tool: `floors` maps each after-tool row (a listener row naming `after-tool`) to
// its floor in tokens; an empty map means no row, and the runner never asks. Once a call's
// `next(e)` resolved with a result or an error (not a deny, and never for the runner's own
// calls or a held fork's), the runner asks /ask/after-tool naming the rows the floors let
// through, bounded by `after_tool_wait_ms` plus 1 s: on the main loop (no `agentId`) a row is skipped while
// the context's tokens, from the last `session.measure` or turn-end reading since the last
// SessionStart, are below its floor; an agent's call, or a context not known, skips none.
// With every row skipped no trip is made. While hidden findings or reports wait, the
// map also names the row turns.wake at floor 0 (`WAKE_FLOOR_ROW`), so the trip is made
// and names that row even when every listener row is below the context; the row is
// absent once those items are taken. The endpoint adds their text and asks no listener
// for that id. The row turns.old-code (`OLD_CODE_FLOOR_ROW`) does the same while the
// endpoint owes the session its old-code line, and is absent once the line is given; the
// runner treats both as any other row. The answer's `context` goes into the result's
// `context` after the guards' lines. The trip is timed as the hook-time event `after-tool`
// and left out of the tool.call event's own time. For a tool the hello's `after_tool_io`
// names, `call` also carries `tool_input`, the call's input, and `tool_response`, the
// result's `result`; when the body with them would pass the endpoint's 4 MiB body less
// IO_MARGIN_BYTES (or can't be written as JSON), it carries neither and
// `tool_io_dropped: true`, and the call is still asked about. A hello naming none, or an
// endpoint that sends no `after_tool_io`, adds neither to any call.
//
// Usage: on each `session.measure` whose `changed` names `context` or `rateLimits`, and
// at each main-loop `turn.complete` from `$.session.usage()`, the runner posts the
// reading, as Claude gave it less any `breakdown`, on /report/usage, outside the report
// queue, and does not wait for the answer. A measure carries no `startedAt`; the
// turn-end reading does. The context's `tokens` in either is what the floors are read
// against.
//
// The fork: on a `fork` line the runner spawns a fork of the main loop with
// `$.agent.spawn({subagentType: 'fork', prompt: WARM_UP, description})`, where
// `description` is the line's `name`, or the subagent type when the line names none.
// The warm-up asks for one word and says the task follows, so the task runs as the fork's
// first resumed round: Claude Code announces a resumed round's answer to the main loop,
// and not the first answer of a fork a plugin spawned. A spawn answered `{deny}`, one
// that throws, and one that names no agent report `fork.lost` `denied: ...`. Else the
// runner holds the agent id (below) and reports `fork.started`, then waits for the
// fork's first turn.complete, the warm-up's, at most 30 s, and reports nothing of its
// answer; none in that time, or one whose reason is not `answer`, reports `fork.lost`
// `gone: ...`. Then it sends the task with `$.session.send({to: {agentId}, text})`, and a
// send that throws or is not delivered reports `fork.lost` `gone: ...`. The round's
// turn.complete, within the line's `round_timeout_ms` (the asker's bound; 120 s when the
// line has none), reports `fork.done` with its answer; none in that time reports
// `fork.lost` `gone: ...`. On a `fork.continue` line a fork that has answered gets
// its next round: a fork the runner still holds (a round open) reports `fork.lost`
// `denied: ...` and nothing is sent; else the runner holds the id for the new delivery and
// sends the text the same way, `fork.started` once it is delivered, then `fork.done` or
// `fork.lost` as for the task round. A fork's turn.complete is never reported as a turn.
// The runner leaves the engine's notice of a finished round (a prompt of origin
// `task-notification`) as the engine sends it.
//
// Held forks: the runner holds a fork's agent id from its spawn, and from a further
// round's line, until the fork's own turn.complete for that round; only the end of the
// process that holds the map lets go of it otherwise. A /clear, a compaction or a resume
// lets go of nothing, so a fork still running after one keeps its calls the fork's.
// A warm-up or round its bound ends reports `fork.lost` `gone: ...` at once, but the fork
// may still be running, so its id stays held until that late turn.complete, which lets
// the id go and reports nothing; a `fork.continue` line for it meanwhile is refused as
// for any open round. A warm-up that ends other than `answer` and a send that fails let
// the id go when they report `fork.lost`, since no turn of the fork is running then. A
// tool call carrying a held id is the fork's: the guards judge it at the call step and
// the ask step as any call, and the runner makes no after-tool ask for it. A fork's calls reach this hook with this plugin as
// `next.origin.plugin`, as the runner's own do, so origin alone tells nothing: a call is
// the runner's own, judged by no guard, only when it carries no `agentId` at all and
// comes from this plugin (or is a TaskStop of a task the runner is stopping now). A call
// with an `agentId` the runner does not hold is judged and asked after as any other.
//
// The prompt's origin: the /ask/context prompt ask (classic.UserPromptSubmit, which runs
// inside a prompt's `next(e)`) carries the origin of the prompt the `prompt.submit` hook
// has in flight: the one whose text equals the hook input's, else the only one in flight.
// While one of the runner's own submits is in flight only a text match counts; none:
// null.
//
// The held note: a steer goes in as a plugin note, which Claude Code sends with the turn's
// next request. A turn that makes no further request (the steer came while the model
// wrote its last answer) ends with the note unsent, and Claude Code holds it for the
// session's next request, whichever starts it. The runner keeps each steer appended into
// the open main turn, with its text, until that turn's turn.complete. There it reads
// `$.session.messages({as: 'api'})`, the messages the next request is built from: a steer
// whose text is in a user message after the last assistant message was carried by no
// request of the turn, and the runner reports `append.held` for it, ahead of the
// turn.complete. A read that fails reports none held. An append that resolves while no
// main turn is open reports `append.held` in place of `append.done`, since no request is
// on its way to carry it.
//
// The endpoint then hands the held steer back on a `submit` line with its text as `note`.
// Before it submits, the runner reads the messages again: the note may have gone out with
// another request since (the person's prompt went first, or a delivery the endpoint handed
// before the held report). A note in a user message before the last assistant message, or
// any note while a main turn is open (that turn's requests carry it), was carried: the
// runner submits nothing and reports `submit.close` with end `carried`. A note in no
// user message is gone (a /clear or a compaction dropped it), and so is one whose messages
// cannot be read: the runner submits the note's text itself as the prompt, so the message
// still reaches the model. Otherwise the note is still held, and the runner submits the
// line's `text`, the prompt that points at it, so the model reads the note once.
//
// A compaction inside that turn's first request may still drop the note, after the runner
// read it held. So the runner keeps the steer it pointed at until the turn.complete of the
// main turn that starts next, and reads the messages there once more: a note in no user
// message before the last assistant message reached no request of the turn, and the
// runner reports `append.held` for the steer again, ahead of the turn.complete. The
// endpoint then hands it back once more, on a `submit` line read as above, and never a
// third time. A read that fails there reports nothing, as at any turn's end.

import type { EngineInterface, Register } from 'claude-code'
import type { MoxiTurnsSession } from '../types'

type Dollar = EngineInterface

const MOD_VERSION = '0.3.26'
const PREVIOUS = 'previous'
const RELAUNCH = 'relaunch'
const RELAUNCH_PROBE_MS = 3000
const TYPED_COMMAND_WAIT_MS = 20_000
const TYPED_COMMAND_PATH = '/ask/typed-command'
const GATE = 'moxi-turns-gate'
const MARGIN_MS = 1000
const REPORT_WAIT_MS = 1000
const HELLO_WAIT_MS = 2000
/** The same on Windows, where a first start after an install took over 8 s. */
const HELLO_WAIT_WINDOWS_MS = 12000
/** The longest session.end waits for `/report/session-end` where its budget reads no
 *  bound: under the hook's own 10 s. */
const SESSION_END_WAIT_MS = 9000
/** The session.end reasons after which nothing is owed: the process goes on (`clear`,
 *  `resume`), or the endpoint ends by itself (`unload`). */
const END_GOES_ON = new Set(['clear', 'resume', 'unload'])
/** How long after the first line the runner reads the session record again for a carried
 *  turn (the carry, above). */
const CARRY_RECHECK_MS = 2000
/** How long a SessionStart that runs before the decision holds for it. */
const DECIDE_WAIT_MS = 1000
/** The switch at the entry to SessionStart's hold: on, a SessionStart whose
 *  `CLAUDE_CODE_ENTRYPOINT` starts with `sdk-` ends its hold at once. */
const SDK_SKIPS_HOLD = true
const IDLE_FAIL_MS = 5000
const SEND_TRIES = 5
const SEND_RETRY_MS = 100
const QUEUE_MAX = 1000
const GATE_DROP = /^moxi-turns-gate: .*\(([a-z-]+)\)$/
const NONCE_LINE = 'moxi-turns-window: '
const LEG = 6
/** What this runner does beyond its leg, named in its session report (`can`). */
const RUNNER_CAN = ['cancel', 'reply-stream']
/** The longest the reply stream gathers a step's text before it posts it. */
const STEP_EVERY_MS = 100
const PLUGIN = 'moxi-turns'
/** A fork's first round: one word, then its task comes as the first resumed round. */
export const WARM_UP = 'Answer with only the word READY. Your real task comes in the next message.'
/** How long the runner waits for a fork's warm-up to complete. */
const WARM_UP_WAIT_MS = 30_000
/** How long the runner waits for a fork's round to complete when its line sets no bound. */
const ROUND_WAIT_MS = 120_000
/** The longest round bound a line may set: the longest timer the runtime keeps. */
const ROUND_WAIT_MAX_MS = 2 ** 31 - 1
/** A guard's bound when its entry names none. */
const GUARD_DEADLINE_MS = 500
/** The catch's refusal: it decides at once and names no guard. */
const CANNOT_CHECK = 'turns could not check this call'
/** The tool question mode guards: refused while no guard table has come. */
const QUESTION_TOOL = 'AskUserQuestion'
/** The refusal of an `AskUserQuestion` call while no guard table has come. */
export const NO_TABLE_DENY = "turns' guards aren't loaded, so question mode can't check this call; ask in prose"
/** The removal guard's pre-filter on `command`, a copy of the Python `REMOVAL_MATCH`: an
 *  `rm` or `rmdir` word, any case, with any run of `\`, `'` and `"` between its letters. A
 *  Python test holds the two equal. */
export const REMOVAL_MATCH = String.raw`\b(r[\\'"]*m([\\'"]*d[\\'"]*i[\\'"]*r)?)(?![A-Za-z_])`
const REMOVAL_RE = new RegExp(REMOVAL_MATCH, 'i')
/** The tools no-nested-agents covers on Claude Code. */
const AGENT_TOOLS = new Set(['Agent', 'Task'])
/** The asks whose dialogs stay up before a table, in a bypass session too. */
const PLAN_TOOLS = new Set(['ExitPlanMode', 'EnterPlanMode'])
/** The refusals of the three guards' stand-ins, before a table and while a line's
 *  `stand_in` names their fact: copies of the Python `guards.seen.STAND_IN_REASONS`,
 *  which a Python test holds equal. */
export const NO_TABLE_REMOVAL_DENY = "turns' guard table, or its removal guard, didn't load, so the removal guard can't check this command; nothing ran. Remove files with literal paths once guards load, or ask the person."
export const NO_TABLE_NESTED_DENY = "turns' guard table, or its no-nested-agents guard, didn't load, so the no-nested-agents guard can't check this call; nothing ran. Finish what you can, then report to your parent agent what else needs doing."
/** The tool-list stand-in's refusal: a copy of the Python `tool_list.NO_GUARD`, which a
 *  Python test holds equal. */
export const NO_TOOL_LIST_DENY = "turns' tool-list guard didn't load, so this session's tool list can't be checked; nothing ran"
/** The tool-list guard's table id. */
const TOOL_LIST_ID = 'turns.tool-list'
/** The run-limit stand-in's refusal: a copy of the Python `run_limit.NO_GUARD`, which a
 *  Python test holds equal. */
export const NO_RUN_LIMIT_DENY = "turns' run-limit guard didn't load, so this session's run limit can't be checked; nothing ran"
/** The run-limit guard's table id. */
const RUN_LIMIT_ID = 'turns.run-limit'
/** The tool-list entry that admits a reporting child's report command. */
const REPORT_COMMAND = 'command:moxi turns report'
/** A reporting child's `moxi turns report` shell command with one safe quoted argument. */
const REPORT_COMMAND_RE = /^[ \t]*moxi[ \t]+turns[ \t]+report[ \t]+(?:'[^']*'|"(?:[^"\\$`]|\\["\\$`])*")[ \t]*(?![\s\S])/
const TOOL_KINDS = new Set(['read', 'search', 'edit'])
export const NO_TABLE_ASK_DENY = "turns' guard table, or a guard that checks permission prompts, didn't load, so no guard can check this permission prompt, and in a bypass session nobody is there to answer it; it was refused. Try again once guards load, or do it another way."
/** The argument a headless session's endpoint is spawned with, after its command. */
export const HEADLESS = '--headless'
/** Question mode's table id: a headless session drops it from any table that holds it. */
const QUESTION_MODE_ID = 'turns.question-mode'
/** Every fact on: what stands in for a record that is missing or can't be used. */
const ALL_ON: LastTable = { removal: true, noNestedAgents: true, askStep: true }
/** No fact on: the stand-ins before any line names one. */
const NONE_ON: LastTable = { removal: false, noNestedAgents: false, askStep: false }
/** The keys of a `tool.call` envelope that are no argument of the tool. */
const NOT_INPUT = new Set(['tool', 'tool_use_id', 'agentId', 'requestMeta', 'consent'])
const SHELL_STOP_MS = 10_000
const STOPPABLE = new Set(['shell', 'monitor'])
const UNLISTED = 'unlisted'
/** A row of a command the person ran with `!`: its input or its output. */
const BASH_ROW = /<bash-(?:input|stdout|stderr)>/
const NOT_STOPPED_AFTER_CLEAR = 'not-stopped-after-clear'
/** What TaskStop says of a task that has already ended. */
const ENDED = /not running|no longer running|already (?:stopped|completed|finished|exited|ended|killed)|has (?:already )?(?:completed|finished|exited|ended)/i
const HOOK_TIMES_MS = 60_000
/** `after_tool.wait_ms`'s default, when the hello names none. */
const AFTER_TOOL_WAIT_MS = 300
/** The largest body the endpoint takes (claude_leg's MAX_BODY). */
const MAX_BODY_BYTES = 4 * 1024 * 1024
/** What an after-tool body carrying a call's input and result leaves free of MAX_BODY_BYTES. */
const IO_MARGIN_BYTES = 256
const HOOK_TIMES_MAX = 1000

const ENDPOINT = { plugin: 'moxi-turns', key: 'endpoint' } as const
const COMMAND = { plugin: 'moxi-turns', key: 'command' } as const
const SESSION = { plugin: 'moxi-turns', key: 'session' } as const

type Hello = { sock: string; sessionReported: Promise<void>; stopWaitMs: number; listenWaitMs: number; firstReadyWaitMs: number; firstReadyAsked: boolean; promptWaitMs: number; stopAfterClear: boolean; afterToolWaitMs: number; afterToolIo: ReadonlySet<string>; moxiCommand?: string }
type Json = Record<string, unknown>
type Report = { kind: string; fields: Json; seq: number; landed: Promise<Json | undefined>; land: (answer?: Json) => void }
/** One entry of the guard table, ready to match. */
export type Guard = {
  id: string
  /** The tool-name patterns, each anchored at both ends. */
  calls: RegExp[]
  who: 'any' | 'main' | 'agents'
  /** Each input field and the regex that must find it. */
  match: [string, RegExp][]
  judge: boolean
  deny: string
  wantsPrompts: boolean
  onError: 'allow' | 'deny'
  deadlineMs: number
  /** `call`: matched at each tool call; `ask`: at each permission ask. */
  step: 'call' | 'ask'
  /** Why the entry can't be matched here (a `match` regex that does not compile), or null. */
  bad: string | null
  /** A break of this entry goes to the log only, never to a line the model reads. */
  logOnly: boolean
}
/** A prompt the `prompt.submit` hook saw. */
type Seen = {
  origin: string | null
  submittedAt: number
  text: string
  turnId: string | null
  /** Its `next(e)` has not settled. */
  inFlight: boolean
  /** classic.UserPromptSubmit asked the endpoint's `prompt` for it. */
  asked: boolean
}
type Win = {
  delivery: string
  /** The submit settled and its settle was reported (or the endpoint ended). */
  closed: boolean
  /** The bound was reported; it is reported once. */
  bounded: boolean
  timer: { cancel: () => void } | null
}

/** Where a held steer's note stands as its own submit comes (`noteStands`). */
export type NoteStands = 'held' | 'carried' | 'gone'

/** A steer appended into the open main turn: its delivery and its text. */
export type Steer = { delivery: string; text: string }

/** A turn.complete of a held fork. */
export type ForkDecision = 'accepted' | 'nothing-found' | 'retry' | 'failed' | 'retired'
export type ForkGate = {
  decision: Promise<ForkDecision>
  decide: (decision: ForkDecision) => void
  released: Promise<void>
  release: () => void
}
type ForkEnd = { reason: unknown; isAborted: boolean; answer: unknown; gate?: ForkGate }
/** A fork the runner holds: its delivery, the ends it has not taken yet, and its waiter.
 *  `lapsed`: its round's bound ended it, and the fork's own turn.complete lets it go.
 *  `dropNotice`: the engine's notice of its finished round is dropped, so the agent
 *  reads its answer once, through the endpoint that checked it. */
export type Fork = { delivery: string; ends: ForkEnd[]; wake: (() => void) | null; lapsed?: boolean; cancelled?: string; dropNotice?: boolean; checking?: boolean; gate?: ForkGate; tools?: string[] }

/** What a SessionStart's ready ask carries from its hook input. */
type ReadyFacts = { source: unknown; session_id: unknown; transcript_path: unknown }

// Module state: a reload starts it over, with a new endpoint.
/** The facts of the last table, from the endpoint's record. */
export type LastTable = { removal: boolean; noNestedAgents: boolean; askStep: boolean }

/** The decision: undefined until the first session.start, then kept. */
let headless: boolean | undefined
/** The first session.start's `isInteractive` as it came, kept beside the decision: each
 *  ready ask carries it as `is_interactive`. Undefined: none came, and the field is left out. */
let isInteractive: unknown
/** The record of the last table, or null: none read yet, or none to use. */
let lastTable: LastTable | null = null
/** `endpoint.json`'s read, made at most once: its parsed text, or `failed`. */
let endpointDoc: Promise<{ doc: unknown } | 'failed'> | null = null
/** Settles once, in the step that sets `headless`. */
let decided: () => void = () => {}
const decidedP = new Promise<void>(resolve => { decided = resolve })
/** The facts of a SessionStart whose hold ran out before the decision, or null. */
let missed: ReadyFacts | null = null
let spawned = false
let hello: Hello | undefined
const typedCommands = new Set<string>()
let ended = false
let helloSeen: () => void = () => {}
let helloP = new Promise<void>(resolve => { helloSeen = resolve })
let turnOpen: string | null = null
/** Whether a watch wants the reply stream: the endpoint's last `stream` line. */
let streamOn = false
/** The reply stream's posts, one after another, so the endpoint gets them in order. */
let stepPosts: Promise<void> = Promise.resolve()
/** The StopFailure kept for the open main turn: its error kind and one-line details. */
let stopFailure: { kind: string | null; details: string | null } | null = null
/** The opening prompt text of the current (or just-ended) main turn, for `replyFromMessages`. */
let turnPromptText = ''
/** The steers appended into the open main turn, in order, each until its turn.complete. */
let steers: Steer[] = []
/** The held steer whose pointing prompt the runner submitted last, with its note, until the
 *  turn.complete of the main turn that started next (`turnId`, set at its turn.start). */
let pointed: { delivery: string; note: string; turnId: string | null } | null = null
let win: Win | null = null
let seq = 0
let queue: Report[] = []
let sending = false
let samples: { event: string; ms: number }[] = []
let samplesArmed = false
/** The latest background shells and Monitors the harness listed, or null before any. */
let tasks: { id: string; type: string }[] | null = null
/** Set while the list cannot be vouched for: a tool call ran since the harness gave it. */
let tasksMarked = true
/** The tool calls in flight, by `tool_use_id`, with the loop each runs in. */
const inflight = new Map<string, string | undefined>()
/** The task ids the runner's own `TaskStop` calls are stopping now. */
const stopping = new Set<string>()
/** The runner's own commands now running, each until its stop has read the mark. */
let ownCommands = 0
/** The guard table the endpoint sent last, in its order. */
let guards: Guard[] = []
/** Set once the endpoint has sent a table, empty or not. */
let tableSeen = false
/** Whether turns' config read when the last table was made (its line's `guards_ok`). A
 *  table made while it didn't counts as no table for the three guards' refusals. */
let guardsOk = true
/** The facts whose stand-ins the last table's line named (`stand_in`). */
let standIn: LastTable = NONE_ON
/** Whether the last table's line named the tool-list stand-in (`stand_in` holds
 *  `tool_list`). */
let toolListStandIn = false
/** Whether the last table's line named the run-limit stand-in (`stand_in` holds
 *  `run_limit`). */
let runLimitStandIn = false
/** The session whose run-limit stand-in refusal the endpoint has taken
 *  (`/run-limit/refused`), or null. */
let runLimitToldFor: string | null = null
/** The prompts waiting for a main turn, in the order seen. */
let waiting: Seen[] = []
/** The prompts of the main turn now running (or of the last one, until the next starts). */
let turnPrompts: Seen[] = []
/** The runner's own `$.prompt.submit` calls not yet settled. */
let ownSubmits = 0
/** Each after-tool row's floor in tokens, by row id; empty: no row. */
let floors: Record<string, number> = {}
/** The main loop's context in tokens, from the last reading since the last SessionStart. */
let contextTokens: number | null = null
/** The forks the runner holds, by agent id, each until its round's turn.complete (its
 *  delivery's end, or after a round its bound ended). Nothing else empties it: a /clear,
 *  a compaction or a resume keeps every entry. */
const held = new Map<string, Fork>()
/** The agent ids whose engine notice of a finished round the runner drops: a checked
 *  child fork's, whose answer the endpoint places itself. */
const dropNoticeAgents = new Set<string>()
/** Tool-list entries keyed by a held fork's agent id, from its fork line. */
const forkToolLists = new Map<string, string[]>()
/** A synthetic tool-list guard entry for one fork agent, or null when it has no list. */
export function forkToolGuard(agentId: unknown): Guard | null {
  if (typeof agentId !== 'string' || !forkToolLists.has(agentId)) return null
  return { id: TOOL_LIST_ID, calls: [/.*/], who: 'any', match: [], judge: true, deny: '', wantsPrompts: false, onError: 'deny', deadlineMs: 1000, step: 'call', bad: null, logOnly: false }
}
/** The latest checked decision for each child id. A late native notice waits on it and
 *  is then dropped; settled promises are tombstones after the round leaves `held`. */
const noticeDecisions = new Map<string, Promise<ForkDecision>>()

/** The exact task id in one engine task notice, or null. Meta notices count. */
export function checkedForkNoticeId(text: unknown, kind: unknown): string | null {
  if (kind !== 'task-notification' || typeof text !== 'string') return null
  const id = /<task-id>\s*([^<]+?)\s*<\/task-id>/.exec(text)?.[1]?.trim()
  return id === undefined || id === '' ? null : id
}

/** Whether one prompt is the engine notice for a checked fork. */
export function checkedForkNotice(text: unknown, kind: unknown,
  agents: ReadonlySet<string> = dropNoticeAgents): boolean {
  const id = checkedForkNoticeId(text, kind)
  return id !== null && agents.has(id)
}

/** Wait for the checked decision behind an engine notice. True means the caller drops
 *  the notice; the resolved decision stays as the late-notice tombstone. */
export async function holdCheckedForkNotice(text: unknown, kind: unknown): Promise<boolean> {
  const id = checkedForkNoticeId(text, kind)
  if (id === null || !dropNoticeAgents.has(id)) return false
  await noticeDecisions.get(id)
  return true
}

const log = ($: Dollar, text: string): void => {
  try {
    $.ui.log(`moxi-turns: ${text}`, { to: 'debug' })
  } catch {
    // nowhere to say it
  }
}

/** A promise that resolves undefined after `ms`, on the plugin's own timer. */
function after<T>($: Dollar, ms: number): Promise<T | undefined> {
  return new Promise(resolve => { $.clock.after(ms, () => resolve(undefined)) })
}

async function post($: Dollar, sock: string, path: string, body: Json): Promise<Json> {
  const r = await $.http.fetch(`http://moxi-turns${path}`, {
    method: 'POST',
    socketPath: sock,
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!r.ok) throw new Error(`HTTP ${r.status}`)
  const v = r.text ? JSON.parse(r.text) : {}
  return v !== null && typeof v === 'object' ? (v as Json) : {}
}

/** An ask: the answer, or undefined when there is no endpoint or it missed `boundMs`. */
async function ask($: Dollar, path: string, body: Json, boundMs: number): Promise<Json | undefined> {
  if (hello === undefined || ended) return undefined
  const sent = post($, hello.sock, path, body).catch(err => {
    log($, `${path} failed: ${String(err)}`)
    return undefined
  })
  return Promise.race([sent, after<Json>($, boundMs)])
}

/** A context ask split across requests shorter than the mod HTTP call's 30 s limit. */
const CONTEXT_POLL_MS = 20_000
async function contextAsk($: Dollar, body: Json, boundMs: number): Promise<Json | undefined> {
  let open = true
  let askId: number | undefined
  const waitMs = Math.min(CONTEXT_POLL_MS, boundMs)
  const cancel = (): void => {
    if (askId === undefined || hello === undefined || ended) return
    const cancelled = askId
    askId = undefined
    void post($, hello.sock, '/ask/context', { ask: cancelled, cancel: true }).catch(err => {
      log($, `/ask/context cancellation failed: ${String(err)}`)
    })
  }
  const polling = async (): Promise<Json | undefined> => {
    let request = { ...body, abandon_ms: boundMs }
    while (open) {
      const answer = await ask($, '/ask/context', { ...request, wait_ms: waitMs }, waitMs + MARGIN_MS)
      if (!open) return undefined
      if (answer === undefined) {
        cancel()
        return undefined
      }
      if (answer.pending !== true) {
        askId = undefined
        return answer
      }
      if (typeof answer.ask !== 'number' || !Number.isInteger(answer.ask)) {
        cancel()
        return undefined
      }
      askId = answer.ask
      request = { ask: answer.ask }
    }
    return undefined
  }
  const expired = after<Json>($, boundMs).then(answer => {
    open = false
    cancel()
    return answer
  })
  return Promise.race([polling(), expired])
}

// -- hook times ----------------------------------------------------------------------------

/** Keeps one hook's time and sends the samples a minute after the first of a batch. */
function sample($: Dollar, event: string, ms: number): void {
  if (ended || !Number.isFinite(ms) || ms < 0) return
  if (samples.length >= HOOK_TIMES_MAX) samples.shift()
  samples.push({ event, ms: Math.round(ms * 1000) / 1000 })
  if (samplesArmed) return
  samplesArmed = true
  $.clock.after(HOOK_TIMES_MS, () => {
    samplesArmed = false
    const batch = samples
    samples = []
    if (hello === undefined || ended || batch.length === 0) return
    post($, hello.sock, '/hook-times', { samples: batch }).catch(err => log($, `hook times not sent: ${String(err)}`))
  })
}

/** A hook's watch: its own time is entry to return, less the time spent in `next`. */
type Watch = { start: number; away: number }
const watch = (): Watch => ({ start: performance.now(), away: 0 })

/** `value`, counting the time since `since` as spent behind the hook (in `next`). */
function behind<T>(w: Watch, since: number, value: T): T {
  w.away += performance.now() - since
  return value
}

function timeHook($: Dollar, event: string, w: Watch): void {
  sample($, event, performance.now() - w.start - w.away)
}

// -- the report queue -------------------------------------------------------------------

function report($: Dollar, kind: string, fields: Json): Promise<Json | undefined> {
  let land: (answer?: Json) => void = () => {}
  const landed = new Promise<Json | undefined>(resolve => { land = resolve })
  if (ended) return Promise.resolve(undefined)
  if (queue.length >= QUEUE_MAX) {
    log($, `report queue full; ${kind} dropped`)
    asksOwed = true
    return Promise.resolve(undefined)
  }
  queue.push({ kind, fields, seq: 0, landed, land })
  void pump($)
  return landed
}

/** Reports and waits for it to land, at most 1 s; none of that before the first line. */
async function reportAndWait($: Dollar, kind: string, fields: Json): Promise<void> {
  const landed = report($, kind, fields)
  if (hello === undefined) return
  await Promise.race([landed, after($, REPORT_WAIT_MS)])
}

async function pump($: Dollar): Promise<void> {
  if (sending || hello === undefined) return
  sending = true
  try {
    while (queue.length > 0 && !ended && hello !== undefined) {
      const item = queue[0]
      if (item === undefined) break
      let tries = 0
      if (item.seq === 0) {
        seq += 1
        item.seq = seq
      }
      let answer: Json | undefined
      for (;;) {
        try {
          answer = await post($, hello.sock, '/report', { seq: item.seq, kind: item.kind, ...item.fields })
          break
        } catch (err) {
          tries += 1
          if (ended) break
          if (tries >= SEND_TRIES) {
            log($, `report ${item.kind} dropped after ${tries} tries: ${String(err)}`)
            break
          }
          await after($, SEND_RETRY_MS)
        }
      }
      queue.shift()
      item.land(answer)
      // A drop owes the whole set, even when it is empty.
      if (answer === undefined) asksOwed = true
      else if (asksOwed && queue.length < QUEUE_MAX) resendAsks()
    }
  } finally {
    sending = false
  }
  if (ended) dropQueue()
}

function dropQueue(): void {
  for (const item of queue) item.land(undefined)
  queue = []
}

// -- the asks -----------------------------------------------------------------------------

/** The longest an ask's title or input runs, in characters. */
export const ASK_TEXT_MAX_CHARS = 8000
/** How long a wait stands with no request of its own before it opens an ask in Claude
 *  Code's own word. */
export const WAIT_ALONE_MS = 1000
/** Claude Code's words for a wait on a prompt, which an ask with no request is titled by.
 *  `dialog open` is no wait: the person most likely opened it. */
export const WAIT_WORDS = new Set(['permission prompt', 'input needed', 'sandbox request', 'worker request', 'goal proposal'])
/** The words whose ask with no request is a question; the others are permissions. */
const QUESTION_WORDS = new Set(['input needed', 'goal proposal'])

/** One open ask as the `asks` report carries it. */
export type Ask = { ask: string; kind: 'permission' | 'question'; title: string; detail: { kind: string | null; rawInput: unknown }; agent_id: string | null; opened_at: number }

type Request = Pick<Ask, 'agent_id' | 'opened_at'> & {
  call: string | null
  wait: number | null
  during: boolean
  record: Ask | null
}

/** The first line of `text` with words in it, cut at `ASK_TEXT_MAX_CHARS`, or null. */
function firstLine(text: unknown): string | null {
  if (typeof text !== 'string') return null
  const start = text.search(/\S/)
  if (start < 0) return null
  const end = text.indexOf('\n', start)
  const line = end < 0 ? text.slice(start) : text.slice(start, end) // noqa: MX7 -- command text
  return line.trimEnd().slice(0, ASK_TEXT_MAX_CHARS) // noqa: MX7 -- a bound on command text
}

/** A permission request's title: the command's first line, the first question, a plan to
 *  approve, or else the tool's name. */
export function askTitle(tool: string, input: Json): string {
  if (tool === 'ExitPlanMode') return 'a plan to approve'
  const questions = input.questions
  const first = Array.isArray(questions) && questions.length > 0 && questions[0] !== null && typeof questions[0] === 'object' ? (questions[0] as Json).question : undefined
  return firstLine(input.command) ?? firstLine(first) ?? (tool === '' ? 'a tool' : tool)
}

/** The input as the record holds it: whole, or its JSON text cut at `ASK_TEXT_MAX_CHARS`. */
export function askInputKept(input: Json): unknown {
  // One extra character distinguishes an exact fit from a cut. Tool inputs are JSON
  // values. Stop reading fields as soon as the prefix is full, even inside a string.
  const limit = ASK_TEXT_MAX_CHARS + 1
  let prefix = ''
  const append = (part: string): void => {
    prefix += part.slice(0, limit - prefix.length) // noqa: MX7 -- a bound on JSON text
  }
  const quoted = (text: string): void => {
    append(JSON.stringify(text.slice(0, limit - prefix.length + 1))) // noqa: MX7 -- JSON text, with a lookahead for a surrogate pair
  }
  const write = (value: unknown): void => {
    if (typeof value === 'string') quoted(value)
    else if (value === null || typeof value !== 'object') append(JSON.stringify(value) ?? 'null')
    else if (Array.isArray(value)) {
      append('[')
      for (let i = 0; i < value.length && prefix.length < limit; i++) {
        if (i !== 0) append(',')
        if (prefix.length < limit) write(value[i])
      }
      append(']')
    } else {
      append('{')
      let first = true
      for (const key in value) {
        if (prefix.length >= limit) break
        if (!Object.hasOwn(value, key)) continue
        const field = (value as Json)[key]
        if (field === undefined || typeof field === 'function' || typeof field === 'symbol') continue
        if (!first) append(',')
        quoted(key)
        append(':')
        if (prefix.length < limit) write(field)
        first = false
      }
      append('}')
    }
  }
  write(input)
  return prefix.length < limit ? input : prefix.slice(0, ASK_TEXT_MAX_CHARS) // noqa: MX7 -- a bound on JSON text
}

/**
 * The set of open asks, by one rule over what the runner hears: the permission requests
 * (`classic.PermissionRequest`) and Claude Code's state (`session.state`, heard through
 * `session.*`).
 *
 * A wait starts at each `waiting` but `dialog open`, and ends at the next state heard. A
 * request belongs to the first wait that starts after it came; until one does, to the wait
 * that stood when it came, if one did. It is finished when its wait ends, when its call
 * returns, when it is decided without a person, or, for the main loop's own, when the main
 * turn ends; a finished request never opens. One that came during a wait moves to the next
 * wait when that wait ends in another `waiting`. A request is open while it isn't finished,
 * its wait stands, and it was passed on undecided. A wait that stands `WAIT_ALONE_MS` with
 * no known request opens one ask in Claude Code's word. The fallback ends when the wait
 * ends or gains a request. The wait remembers that request even after it is finished.
 */
export class Asks {
  private count = 0
  private waits = 0
  private readonly requests = new Map<string, Request>()
  private alone: Ask | null = null
  /** The wait that stands: its number and Claude Code's word, or null. */
  wait: { id: number; word: string | null; known: boolean } | null = null

  constructor(private readonly load: string) {}

  private nextId(): string {
    this.count += 1
    return `${this.load}-${this.count}`
  }

  /** Note a request being judged. Return its id and whether it displaced a fallback. */
  came(e: Json, at: number): { id: string; displaced: boolean } {
    const id = this.nextId()
    const displaced = this.alone !== null
    if (this.wait !== null) this.wait.known = true
    this.alone = null
    this.requests.set(id, {
      agent_id: typeof e.agent_id === 'string' && e.agent_id !== '' ? e.agent_id : null, opened_at: at,
      call: null, wait: this.wait?.id ?? null, during: this.wait !== null, record: null,
    })
    return { id, displaced }
  }

  has(id: string): boolean {
    return this.requests.has(id)
  }

  /** The request was passed on undecided. A finished one stays finished. */
  passed(id: string, tool: string, input: Json, call: string | null): void {
    const r = this.requests.get(id)
    if (r === undefined) return
    r.call = call
    r.record = {
      ask: id, kind: tool === 'AskUserQuestion' ? 'question' : 'permission',
      title: askTitle(tool, input),
      detail: { kind: tool === '' ? null : tool, rawInput: askInputKept(input) },
      agent_id: r.agent_id, opened_at: r.opened_at,
    }
  }

  finish(id: string): void {
    this.requests.delete(id)
  }

  /** The calls tied to an unfinished request. */
  tied(): Set<string> {
    const out = new Set<string>()
    for (const r of this.requests.values()) if (r.call !== null) out.add(r.call)
    return out
  }

  /** A state was heard; true when it started a wait. */
  heard(status: unknown, word: unknown): boolean {
    const waits = status === 'waiting' && word !== 'dialog open'
    const next = waits ? { id: (this.waits += 1), word: typeof word === 'string' ? word : null, known: false } : null
    const old = this.wait
    for (const [id, r] of this.requests) {
      if (old !== null && r.wait === old.id) {
        if (r.during && next !== null) {
          r.wait = next.id
          r.during = false
          next.known = true
        } else {
          this.requests.delete(id)
        }
      } else if (r.wait === null && next !== null) {
        r.wait = next.id
        r.during = false
        next.known = true
      }
    }
    this.alone = null
    this.wait = next
    return next !== null
  }

  /** Call `call` returned: its request is finished. */
  returned(call: string): void {
    for (const [id, r] of this.requests) if (r.call === call) this.requests.delete(id)
  }

  /** The main turn ended: the main loop's own requests are finished. */
  mainTurnEnded(): void {
    for (const [id, r] of this.requests) if (r.agent_id === null) this.requests.delete(id)
  }

  /** Whether wait `waitId` still stands with no request of its own and no ask of its own. */
  lonely(waitId: number): boolean {
    return this.wait?.id === waitId && !this.wait.known && this.alone === null
  }

  /** The standing wait, lonely, opens its ask in Claude Code's word; false when it has none. */
  openAlone(waitId: number, at: number): boolean {
    const word = this.wait?.word ?? null
    if (!this.lonely(waitId) || word === null || !WAIT_WORDS.has(word)) return false
    this.alone = { ask: this.nextId(), kind: QUESTION_WORDS.has(word) ? 'question' : 'permission', title: word, detail: { kind: null, rawInput: null }, agent_id: null, opened_at: at }
    return true
  }

  /** The open asks, in the order they came. */
  open(): Ask[] {
    const out: Ask[] = []
    const standing = this.wait?.id
    for (const r of this.requests.values()) {
      if (r.record !== null && standing !== undefined && r.wait === standing) {
        out.push(r.record)
      }
    }
    if (this.alone !== null) out.push(this.alone)
    return out
  }
}

/** This load's asks; its ids start with a token of its own, so no load reuses one. */
const asks = new Asks(Math.random().toString(36).slice(2, 10))
/** The ids of the set the last `asks` report carried. */
let asksSent = '[]'
/** Set when a report was dropped: the set goes again after the next report that lands. */
let asksOwed = false
/** The calls in flight that a permission request can be tied to, by `tool_use_id`. */
const callsNow = new Map<string, Json>()

/** Queues an `asks` report when the set changed. Nothing here throws. */
function sendAsks($: Dollar): void {
  try {
    const now = asks.open()
    const ids = JSON.stringify(now.map(a => a.ask))
    if (ids === asksSent) return
    asksSent = ids
    void report($, 'asks', { asks: now })
  } catch (err) {
    log($, `the asks were not reported: ${String(err)}`)
  }
}

/** Queues the whole set again, after a report was dropped. Nothing here throws. */
function resendAsks(): void {
  asksOwed = false
  try {
    const now = asks.open()
    asksSent = JSON.stringify(now.map(a => a.ask))
    let land: (answer?: Json) => void = () => {}
    const landed = new Promise<Json | undefined>(resolve => { land = resolve })
    queue.push({ kind: 'asks', fields: { asks: now }, seq: 0, landed, land })
  } catch {
    asksOwed = true
  }
}

/** The call in flight a permission request is for: of the same tool and agent, not tied
 *  to another request, by equal input first. */
function callOf(e: Json, input: Json): string | null {
  const tool = e.tool_name
  const agent = typeof e.agent_id === 'string' && e.agent_id !== '' ? e.agent_id : undefined
  const tied = asks.tied()
  const candidates: [string, Json][] = []
  for (const [id, call] of callsNow) {
    if (tied.has(id) || call.tool !== tool || call.agentId !== agent) continue
    candidates.push([id, call])
  }
  if (candidates.length > 1) {
    for (const [id, call] of candidates) if (sameInput(input, inputOf(call))) return id
  }
  return candidates[0]?.[0] ?? null
}

/** Compare the JSON inputs without serializing either one. */
function sameInput(left: unknown, right: unknown): boolean {
  if (left === right) return true
  if (left === null || right === null || typeof left !== 'object' || typeof right !== 'object') return false
  if (Array.isArray(left) !== Array.isArray(right)) return false
  const a = left as Json
  const b = right as Json
  const keys = Object.keys(a).filter(key => a[key] !== undefined)
  const other = Object.keys(b).filter(key => b[key] !== undefined)
  return keys.length === other.length && keys.every((key, i) => key === other[i] && sameInput(a[key], b[key]))
}

/** A permission request came; its id, or null where it could not be kept. */
function askCame($: Dollar, e: Json): string | null {
  try {
    const { id, displaced } = asks.came(e, Date.now() / 1000)
    if (displaced) void Promise.resolve().then(() => sendAsks($))
    return id
  } catch (err) {
    log($, `the ${String(e.tool_name)} ask was not kept: ${String(err)}`)
    return null
  }
}

/** The request was decided without a person, or its hook ended without passing it on. */
function askDecided($: Dollar, id: string | null): void {
  if (id === null) return
  try {
    asks.finish(id)
  } catch (err) {
    log($, `the asks were not changed: ${String(err)}`)
  }
}

/** The hooks behind answered the request: with a `decision` nobody was asked. */
function askAnswered($: Dollar, id: string | null, e: Json, r: unknown): void {
  if (id === null) return
  try {
    const decision = r !== null && typeof r === 'object' ? (r as Json).decision : undefined
    if (decision !== undefined && decision !== null) asks.finish(id)
    else if (asks.has(id)) {
      const tool = typeof e.tool_name === 'string' ? e.tool_name : ''
      const input = askInput(e)
      asks.passed(id, tool, input, callOf(e, input))
      sendAsks($)
    }
  } catch (err) {
    log($, `the asks were not changed: ${String(err)}`)
  }
}

/** Claude Code's state was heard. */
function stateHeard($: Dollar, e: Json): void {
  try {
    if (asks.heard(e.status, e.waitingFor)) {
      const waitId = asks.wait?.id
      if (waitId !== undefined) {
        $.clock.after(WAIT_ALONE_MS, () => {
          try {
            if (asks.openAlone(waitId, Date.now() / 1000)) sendAsks($)
          } catch (err) {
            log($, `the wait's ask was not opened: ${String(err)}`)
          }
        })
      }
    }
    sendAsks($)
  } catch (err) {
    log($, `the state was not taken: ${String(err)}`)
  }
}

/** A change the asks take from another hook: a call returned, the main turn ended. */
function asksChange($: Dollar, change: () => void): void {
  try {
    change()
    sendAsks($)
  } catch (err) {
    log($, `the asks were not changed: ${String(err)}`)
  }
}

// -- the window (the tie) -----------------------------------------------------------------

function arm($: Dollar, w: Win, ms: number): void {
  w.timer?.cancel()
  w.timer = null
  if (w.closed || w.bounded || win !== w || turnOpen !== null) return
  w.timer = $.clock.after(ms, () => {
    if (w.closed || w.bounded || win !== w || turnOpen !== null) return
    w.bounded = true
    w.timer = null
    // A report, not a close: the endpoint fails the window by it only while its prompt
    // is not admitted. The submit's settle is still reported when it comes.
    void report($, 'submit.bound', { delivery: w.delivery, reason: `unsettled after ${IDLE_FAIL_MS} ms with no turn open` })
  })
}

function stopTimer(w: Win | null): void {
  w?.timer?.cancel()
  if (w) w.timer = null
}

function settle($: Dollar, w: Win, end: 'resolve' | 'drop' | 'fail', reason: string | null): void {
  if (w.closed) return
  w.closed = true
  stopTimer(w)
  if (win === w) win = null
  // A submit that did not go in opens no turn whose end could read the note.
  if (end !== 'resolve' && pointed?.delivery === w.delivery && pointed.turnId === null) pointed = null
  void report($, 'submit.close', { delivery: w.delivery, end, reason })
}

/** The refusal reason a drop names: the gate's code, else `dropped`. */
function dropReason(text: string): string {
  const m = GATE_DROP.exec(text)
  return m?.[1] ?? 'dropped'
}

async function gateLoaded($: Dollar): Promise<boolean> {
  try {
    return (await $.command.list()).some(c => c.name === GATE)
  } catch {
    return false
  }
}

/** The endpoint's mod.sock path, kept in $.state for the gate. */
async function writeSock($: Dollar): Promise<void> {
  if (hello === undefined || ended) return
  await $.state.set(ENDPOINT, { sock: hello.sock })
}

/** Open the window of `delivery` and submit `text` in it. `note`: the held note `text`
 *  points at, which the end of the turn the submit opens reads again (`pointed`). */
async function openWindow($: Dollar, delivery: string, text: string, nonce: string, note?: string): Promise<void> {
  // A new submit means the endpoint closed the last window. If that submit is still
  // pending it reports its settle when it comes; its bound no longer counts.
  if (win !== null) {
    stopTimer(win)
    win = null
  }
  if (!(await gateLoaded($))) {
    void report($, 'submit.close', { delivery, end: 'drop', reason: 'unsupported' })
    return
  }
  try {
    await writeSock($)
  } catch (err) {
    void report($, 'submit.close', { delivery, end: 'fail', reason: `the mod.sock path was not written: ${String(err)}` })
    return
  }
  const w: Win = { delivery, closed: false, bounded: false, timer: null }
  win = w
  if (note !== undefined) pointed = { delivery, note, turnId: null }
  arm($, w, IDLE_FAIL_MS)
  let submitted: ReturnType<Dollar['prompt']['submit']>
  // Counted in flight until the call settles, whatever the window does: a bound or the
  // endpoint's end closes the window while the call still runs.
  let counted = true
  const uncount = (): void => {
    if (counted) {
      counted = false
      ownSubmits -= 1
    }
  }
  ownSubmits += 1
  try {
    submitted = $.prompt.submit({ text: `${NONCE_LINE}${nonce}\n${text}` })
  } catch (err) {
    uncount()
    settle($, w, 'fail', `rejected: ${String(err)}`)
    return
  }
  submitted.then(
    r => {
      uncount()
      if (w.closed) return
      if (w.bounded) log($, `submit ${delivery} settled after its bound`)
      if (typeof r.drop === 'string') settle($, w, 'drop', dropReason(r.drop))
      else settle($, w, 'resolve', null)
    },
    err => {
      uncount()
      if (!w.closed) settle($, w, 'fail', `rejected: ${String(err)}`)
    },
  )
}

// -- the endpoint's lines -------------------------------------------------------------------

const str = (v: unknown): string | undefined => (typeof v === 'string' ? v : undefined)
const num = (v: unknown, d: number): number => (typeof v === 'number' && Number.isFinite(v) && v >= 0 ? v : d)

async function live($: Dollar, askId: unknown): Promise<void> {
  // The list's entries go unjudged and uncounted: the endpoint judges the waiting ones
  // and counts the busy. An unreadable subagent list is unknown, sent as null, which the
  // endpoint counts as busy: never as 0. An unreadable box counts as a draft, and its
  // `box` is null, so a reader can tell a draft from a box that was not read.
  let agents: Record<string, unknown>[] | null = null
  let draft = true
  let box: 'draft' | 'empty' | null = null
  try {
    agents = (await $.agent.list()).map(a => ({
      id: a.id,
      type: a.type,
      status: a.status,
      ...(a.parentId !== undefined ? { parentId: a.parentId } : {}),
      ...(a.teammateId !== undefined ? { teammateId: a.teammateId } : {}),
    }))
  } catch {
    agents = null
  }
  try {
    draft = (await $.prompt.read()).text !== ''
    box = draft ? 'draft' : 'empty'
  } catch {
    draft = true // an unreadable box counts as a draft
    box = null
  }
  await ask($, '/live', { ask: askId, agents, draft, box }, REPORT_WAIT_MS)
}

/** The text of one message, its text blocks joined. */
function messageText(m: unknown): string {
  const { content } = (m ?? {}) as { content?: unknown }
  if (typeof content === 'string') return content
  if (!Array.isArray(content)) return ''
  return content.filter(b => (b as { type?: unknown } | null)?.type === 'text')
    .map(b => String((b as { text?: unknown }).text ?? '')).join('')
}

/** The session's recent turns for a `recent` line: the last `count` (prompt, answer)
 *  pairs from the messages the next request is built from, oldest first. */
export function recentFromMessages(messages: unknown, count: number): [string, string][] {
  if (!Array.isArray(messages) || count <= 0) return []
  const pairs: [string, string][] = []
  let prompt: string | null = null
  let answer = ''
  for (const m of messages) {
    const { role } = (m ?? {}) as { role?: unknown }
    const text = messageText(m)
    if (role === 'user' && text !== '') {
      if (prompt !== null && answer !== '') pairs.push([prompt, answer])
      prompt = text
      answer = ''
    } else if (role === 'assistant' && prompt !== null && text !== '') {
      answer = text
    }
  }
  if (prompt !== null && answer !== '') pairs.push([prompt, answer])
  return pairs.slice(-count)
}

async function recentTurns($: Dollar, askId: unknown, count: number): Promise<void> {
  let turns: [string, string][] = []
  try {
    turns = recentFromMessages(await $.session.messages({ as: 'api' }), count)
  } catch (err) {
    log($, `the recent turns were not read: ${String(err)}`)
  }
  await ask($, '/recent', { ask: askId, turns }, REPORT_WAIT_MS)
}

/** Whether a user message carries a tool_result block: part of a running turn, never a
 *  new turn's prompt, even when Claude Code attaches context text blocks beside it. */
function isToolResultMessage(m: unknown): boolean {
  const { role, content } = (m ?? {}) as { role?: unknown; content?: unknown }
  if (role !== 'user' || !Array.isArray(content)) return false
  return content.some(b => (b as { type?: unknown } | null)?.type === 'tool_result')
}

/** The main loop's visible assistant text in the current turn so far, from the messages
 *  the next request is built from (`$.session.messages({as: 'api'})`). Non-empty
 *  assistant messages after the turn's opening user prompt are joined with a blank line;
 *  thinking and tool_use blocks are left out. Returns null when there is no visible text
 *  yet. */
export function replyFromMessages(messages: unknown, promptText?: string): string | null {
  if (!Array.isArray(messages) || messages.length === 0) return null
  let start = -1
  if (typeof promptText === 'string' && promptText !== '') {
    for (let i = messages.length - 1; i >= 0; i -= 1) {
      const m = messages[i]
      if ((m as { role?: unknown } | null)?.role !== 'user' || isToolResultMessage(m)) continue
      if (messageText(m).includes(promptText)) {
        start = i
        break
      }
    }
  }
  if (start < 0) {
    for (let i = messages.length - 1; i >= 0; i -= 1) {
      const m = messages[i]
      if ((m as { role?: unknown } | null)?.role !== 'user' || isToolResultMessage(m)) continue
      if (messageText(m) !== '') {
        start = i
        break
      }
    }
  }
  if (start < 0) return null
  const parts: string[] = []
  for (let i = start + 1; i < messages.length; i += 1) {
    const m = messages[i]
    if ((m as { role?: unknown } | null)?.role !== 'assistant') continue
    const text = messageText(m)
    if (text !== '') parts.push(text)
  }
  return parts.length > 0 ? parts.join('\n\n') : null
}

async function replyText($: Dollar, askId: unknown): Promise<void> {
  let text: string | null = null
  try {
    text = replyFromMessages(await $.session.messages({ as: 'api' }), turnPromptText)
  } catch (err) {
    log($, `the reply text was not read: ${String(err)}`)
  }
  await ask($, '/reply', { ask: askId, text }, REPORT_WAIT_MS)
}

async function agentList($: Dollar, askId: unknown): Promise<void> {
  // The list as the engine records it, read on this ask, unmapped: the endpoint maps the
  // states. An unreadable list is sent as null, which the endpoint reads as not complete.
  let entries: Record<string, unknown>[] | null = null
  try {
    entries = (await $.agent.list()).map(a => ({
      id: a.id,
      type: a.type,
      description: a.description,
      status: a.status,
      ...(a.parentId !== undefined ? { parentId: a.parentId } : {}),
      ...(a.teammateId !== undefined ? { teammateId: a.teammateId } : {}),
    }))
  } catch {
    entries = null
  }
  await ask($, '/agents', { ask: askId, entries }, REPORT_WAIT_MS)
}

async function append($: Dollar, delivery: string, text: string): Promise<void> {
  try {
    const r = await $.session.append({ message: { type: 'user', content: [{ type: 'text', text }] } })
    const deny = (r as { deny?: string }).deny
    if (deny !== undefined) {
      void report($, 'append.failed', { delivery, reason: deny })
    } else if (turnOpen === null) {
      // The turn ended while the call ran: no request is on its way to carry the note.
      log($, `steer ${delivery} went in after its turn ended; it is held`)
      void report($, 'append.held', { delivery })
    } else {
      steers.push({ delivery, text })
      void report($, 'append.done', { delivery })
    }
  } catch (err) {
    void report($, 'append.failed', { delivery, reason: String(err) })
  }
}

/** The steers of `of` that no request carried: each whose text is in a user message after
 *  the last assistant message of `messages`, the messages the next request is built from
 *  (`$.session.messages({as: 'api'})`). Anything else read carries nothing. */
export function unsent(messages: unknown, of: readonly Steer[]): string[] {
  if (!Array.isArray(messages) || of.length === 0) return []
  const last = messages.findLastIndex(m => (m as { role?: unknown } | null)?.role === 'assistant')
  const texts: string[] = []
  for (const m of messages.slice(last + 1)) {
    const { role, content } = (m ?? {}) as { role?: unknown; content?: unknown }
    if (role !== 'user' || !Array.isArray(content)) continue
    for (const b of content) {
      const { type, text } = (b ?? {}) as { type?: unknown; text?: unknown }
      if (type === 'text' && typeof text === 'string') texts.push(text)
    }
  }
  return of.filter(s => s.text !== '' && texts.some(t => t.includes(s.text))).map(s => s.delivery)
}

/** Where a held steer's note stands when its own submit comes, read from `messages`, the
 *  messages the next request is built from (`$.session.messages({as: 'api'})`), and
 *  `turnIsOpen`, whether a main turn is open: `gone` when no user message holds it (or
 *  `messages` is no list); `carried` when a user message before the last assistant
 *  message holds it, or when it is anywhere while a main turn is open (that turn's
 *  requests carry it); else `held`. */
export function noteStands(messages: unknown, note: string, turnIsOpen: boolean): NoteStands {
  const { carried, trailing } = noteRows(messages, note)
  if (!carried && !trailing) return 'gone'
  if (turnIsOpen) return 'carried'
  return carried && !trailing ? 'carried' : 'held'
}

/** Whether a request carried `note`: a user message of `messages` before the last
 *  assistant message holds it. */
export function noteReached(messages: unknown, note: string): boolean {
  return noteRows(messages, note).carried
}

/** Where user messages of `messages` hold `note`: `carried`, one before the last assistant
 *  message; `trailing`, one after it. Neither when `messages` is no list. */
function noteRows(messages: unknown, note: string): { carried: boolean; trailing: boolean } {
  let carried = false
  let trailing = false
  if (!Array.isArray(messages)) return { carried, trailing }
  const last = messages.findLastIndex(m => (m as { role?: unknown } | null)?.role === 'assistant')
  messages.forEach((m, i) => {
    const { role, content } = (m ?? {}) as { role?: unknown; content?: unknown }
    if (role !== 'user' || !Array.isArray(content)) return
    for (const b of content) {
      const { type, text } = (b ?? {}) as { type?: unknown; text?: unknown }
      if (type !== 'text' || typeof text !== 'string' || !text.includes(note)) continue
      if (i > last) trailing = true
      else carried = true
    }
  })
  return { carried, trailing }
}

/** Whether the note `p` points at reached no request of the turn that just completed; false
 *  when the messages cannot be read, as at any turn's end. */
async function noteMissed($: Dollar, p: { delivery: string; note: string }): Promise<boolean> {
  try {
    return !noteReached(await $.session.messages({ as: 'api' }), p.note)
  } catch (err) {
    log($, `the messages were not read at the end of held steer ${p.delivery}'s turn, so its note reads carried: ${String(err)}`)
    return false
  }
}

/** Where the note of the held steer `delivery` stands as its submit comes; `gone` when the
 *  messages cannot be read, so the note's text goes in itself and is never lost. */
async function heldNote($: Dollar, delivery: string, note: string): Promise<NoteStands> {
  try {
    return noteStands(await $.session.messages({ as: 'api' }), note, turnOpen !== null)
  } catch (err) {
    log($, `the messages were not read at held steer ${delivery}'s submit: ${String(err)}`)
    return 'gone'
  }
}

/** The steers of the turn that just completed which Claude Code holds for the next
 *  request; none when the messages cannot be read. */
async function heldSteers($: Dollar, of: readonly Steer[]): Promise<string[]> {
  if (of.length === 0) return []
  try {
    return unsent(await $.session.messages({ as: 'api' }), of)
  } catch (err) {
    log($, `the messages were not read, so no steer reads held: ${String(err)}`)
    return []
  }
}

// -- the fork ---------------------------------------------------------------------------

/** What a fork needs of the engine and the leg; the runner passes `$`'s own calls. */
export type ForkEngine = {
  spawn: (args: { subagentType: string; prompt: string; description: string; model?: string }) => Promise<{ agentId?: string; deny?: string }>
  send: (args: { to: { agentId: string }; text: string }) => Promise<{ isDelivered: boolean; reason?: string }>
  after: (ms: number, then: () => void) => { cancel: () => void }
  report: (kind: 'fork.started' | 'fork.done' | 'fork.released' | 'fork.lost', fields: Json) => Promise<Json | undefined>
}

function newForkGate(): ForkGate {
  let decide: (decision: ForkDecision) => void = () => {}
  let release: () => void = () => {}
  return {
    decision: new Promise(resolve => { decide = resolve }),
    decide,
    released: new Promise(resolve => { release = resolve }),
    release,
  }
}

function decisionOf(answer: Json | undefined, delivery: string): ForkDecision | undefined {
  const fork = answer?.fork
  if (fork === null || typeof fork !== 'object' || Array.isArray(fork)) return undefined
  const fields = fork as Json
  if (fields.delivery !== delivery) return undefined
  const decision = fields.decision
  return decision === 'accepted' || decision === 'nothing-found' || decision === 'retry'
    || decision === 'failed' || decision === 'retired' ? decision : undefined
}

/** Hold a checked child completion behind its endpoint decision, then mark the engine
 *  hook released after the hook below has returned. */
export async function checkedForkTurn<T>(gate: ForkGate, next: () => Promise<T>): Promise<T> {
  await gate.decision
  try {
    return await next()
  } finally {
    gate.release()
  }
}

/** The fork's next turn.complete, or undefined when none comes within `ms`. */
async function forkEnd(engine: ForkEngine, f: Fork, ms: number): Promise<ForkEnd | undefined> {
  if (f.ends.length === 0) {
    let wake: () => void = () => {}
    const woke = new Promise<void>(resolve => { wake = resolve })
    f.wake = wake
    const timer = engine.after(ms, wake)
    await woke
    f.wake = null
    timer.cancel()
  }
  return f.ends.shift()
}

/** A turn.complete in an agent's loop: a held fork's waiter takes it. One that ends a
 *  round its bound already ended lets the fork's id go, and nothing more. */
export function noteForkEnd(forks: Map<string, Fork>, agentId: unknown, e: { reason: unknown; isAborted: unknown; answer: unknown }): ForkGate | undefined {
  const f = typeof agentId === 'string' ? forks.get(agentId) : undefined
  if (f === undefined) return undefined
  if (f.lapsed === true) {
    forks.delete(agentId as string)
    forkToolLists.delete(agentId as string)
    return undefined
  }
  const gate = f.dropNotice === true && f.checking === true ? newForkGate() : undefined
  if (gate !== undefined && typeof agentId === 'string') {
    f.gate = gate
    noticeDecisions.set(agentId, gate.decision)
  }
  f.ends.push({ reason: e.reason, isAborted: e.isAborted === true, answer: e.answer, ...(gate === undefined ? {} : { gate }) })
  f.wake?.()
  return gate
}

/** Stop a fork whose invocation ended, and release the round waiting on its answer. */
export async function cancelFork($: Dollar, forks: Map<string, Fork>, agentId: string): Promise<void> {
  const f = forks.get(agentId)
  if (f === undefined) return
  f.cancelled = 'the invocation ended'
  f.gate?.decide('failed')
  f.wake?.()
  const deadline = after<undefined>($, SHELL_STOP_MS) as Promise<undefined>
  const result = await stopOne($, agentId, deadline)
  if (result !== null && 'left' in result) log($, `the checked child fork ${agentId} was not stopped: ${result.left.why}`)
}

/** A line's `round_timeout_ms`: the asker's bound on the round, or the default when the
 *  line has none or one that is not a number above 0 and within the runtime's timers. */
export function roundWaitMs(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) && value > 0 && value <= ROUND_WAIT_MAX_MS ? value : ROUND_WAIT_MS
}

/** The `fork` line: spawn with the warm-up, then give the task as the first resumed round,
 *  waiting `roundMs` for its answer. `forks` holds the fork's id from the spawn until its
 *  own turn.complete for the round. */
export async function runFork(engine: ForkEngine, forks: Map<string, Fork>, delivery: string, text: string, roundMs = ROUND_WAIT_MS, opts: { name?: string; fresh?: boolean; dropNotice?: boolean; tools?: string[]; model?: string } = {}): Promise<void> {
  const lostBefore = (reason: string) => engine.report('fork.lost', { delivery, reason })
  const subagentType = opts.fresh === true ? 'general-purpose' : 'fork'
  const description = opts.name !== undefined && opts.name !== '' ? opts.name : subagentType
  let agentId: string | undefined
  try {
    const r = opts.fresh === true
      ? await engine.spawn({ subagentType, prompt: text, description, ...(opts.model ? { model: opts.model } : {}) })
      : await engine.spawn({ subagentType, prompt: WARM_UP, description })
    if (r.deny !== undefined) return lostBefore(`denied: ${r.deny}`)
    agentId = r.agentId
  } catch (err) {
    return lostBefore(`denied: the spawn failed: ${String(err)}`)
  }
  if (typeof agentId !== 'string' || agentId === '') return lostBefore('denied: the spawn named no agent')
  const f: Fork = { delivery, ends: [], wake: null, dropNotice: opts.dropNotice === true, checking: opts.fresh === true, tools: opts.tools }
  forks.set(agentId, f)
  if (opts.tools !== undefined && opts.tools.length > 0) forkToolLists.set(agentId, opts.tools)
  if (f.dropNotice === true) dropNoticeAgents.add(agentId)
  void engine.report('fork.started', { delivery, agent_id: agentId })
  if (opts.fresh === true) {
    const end = await forkEnd(engine, f, roundMs)
    if (end === undefined) {
      if (f.cancelled !== undefined) return forkLost(engine, forks, agentId, f, f.cancelled)
      return lapse(engine, f, `the fork did not answer within ${roundMs / 1000} s`)
    }
    await finishForkRound(engine, forks, agentId, f, end)
    return
  }
  const warm = await forkEnd(engine, f, WARM_UP_WAIT_MS)
  if (warm === undefined) return lapse(engine, f, `the warm-up did not complete within ${WARM_UP_WAIT_MS / 1000} s`)
  if (warm.reason !== 'answer' || warm.isAborted) return forkLost(engine, forks, agentId, f, `the warm-up ended ${warm.isAborted ? 'aborted' : String(warm.reason)}`)
  f.checking = true
  await round(engine, forks, agentId, f, text, false, roundMs)
}

/** The `fork.continue` line: a fork that has answered gets `text` as its next round,
 *  waiting `roundMs` for its answer. */
export async function runRound(engine: ForkEngine, forks: Map<string, Fork>, delivery: string, agentId: string, text: string, roundMs = ROUND_WAIT_MS, opts: { dropNotice?: boolean; tools?: string[] } = {}): Promise<void> {
  if (forks.has(agentId)) {
    await engine.report('fork.lost', { delivery, reason: 'denied: a round of the fork is still open' })
    return
  }
  const f: Fork = { delivery, ends: [], wake: null, dropNotice: opts.dropNotice === true || dropNoticeAgents.has(agentId), checking: true, tools: opts.tools ?? forkToolLists.get(agentId) }
  if (opts.tools !== undefined && opts.tools.length > 0) forkToolLists.set(agentId, opts.tools)
  forks.set(agentId, f)
  if (f.dropNotice === true) dropNoticeAgents.add(agentId)
  await round(engine, forks, agentId, f, text, true, roundMs)
}

/** The fork's delivery settles lost, gone, with no turn of it running: the runner lets go
 *  of its id. */
function forkLost(engine: ForkEngine, forks: Map<string, Fork>, agentId: string, f: Fork, why: string): void {
  f.gate?.decide('failed')
  if (forks.get(agentId) === f) forks.delete(agentId)
  void engine.report('fork.lost', { delivery: f.delivery, reason: `gone: ${why}` })
}

/** A bound ended the fork's turn: its delivery settles lost, gone, at once, but the fork
 *  may still be running, so the runner holds its id until the fork's own turn.complete,
 *  which reports nothing further. */
function lapse(engine: ForkEngine, f: Fork, why: string): void {
  f.lapsed = true
  f.gate?.decide('failed')
  void engine.report('fork.lost', { delivery: f.delivery, reason: `gone: ${why}` })
}

/** One round of a held fork: send `text`, then its turn.complete within `ms` is the
 *  delivery's end. `started`: report the start once the engine took the text (a further
 *  round's). */
async function round(engine: ForkEngine, forks: Map<string, Fork>, agentId: string, f: Fork, text: string, started: boolean, ms: number): Promise<void> {
  let sent: { isDelivered: boolean; reason?: string }
  try {
    sent = await engine.send({ to: { agentId }, text })
  } catch (err) {
    return forkLost(engine, forks, agentId, f, `the task was not sent: ${String(err)}`)
  }
  if (!sent.isDelivered) return forkLost(engine, forks, agentId, f, `the task was not delivered: ${sent.reason ?? 'no reason given'}`)
  if (started) void engine.report('fork.started', { delivery: f.delivery, agent_id: agentId })
  const end = await forkEnd(engine, f, ms)
  if (end === undefined) {
    if (f.cancelled !== undefined) return forkLost(engine, forks, agentId, f, f.cancelled)
    return lapse(engine, f, `the fork did not answer within ${ms / 1000} s`)
  }
  await finishForkRound(engine, forks, agentId, f, end)
}

/** Report one completed round. A checked round releases its engine hook only after the
 *  endpoint's explicit decision, then tells the endpoint that a retry may start. */
async function finishForkRound(engine: ForkEngine, forks: Map<string, Fork>, agentId: string, f: Fork, end: ForkEnd): Promise<void> {
  const fields = { delivery: f.delivery, answer: typeof end.answer === 'string' ? end.answer : null, reason: end.reason, is_aborted: end.isAborted }
  if (f.dropNotice !== true) {
    if (forks.get(agentId) === f) forks.delete(agentId)
    await engine.report('fork.done', fields)
    return
  }
  const answer = await engine.report('fork.done', fields)
  const decision = decisionOf(answer, f.delivery)
  end.gate?.decide(decision ?? 'failed')
  if (end.gate !== undefined) await end.gate.released
  if (forks.get(agentId) === f) forks.delete(agentId)
  await engine.report('fork.released', { delivery: f.delivery })
  if (decision === undefined) {
    await engine.report('fork.lost', { delivery: f.delivery, reason: 'gone: the endpoint did not acknowledge the checked answer' })
  }
}

/** The runner's own fork engine: `$`'s spawn, send and clock, and the report queue. */
function forkEngine($: Dollar): ForkEngine {
  return {
    spawn: args => $.agent.spawn(args),
    send: args => $.session.send(args),
    after: (ms, then) => $.clock.after(ms, then),
    report: (kind, fields) => report($, kind, fields),
  }
}

/** Is this tool call the runner's own, judged by no guard? Only a call with no `agentId`
 *  at all, from this plugin or a TaskStop of a task the runner is stopping now. A call
 *  with any `agentId`, a fork's among them, is never the runner's own. */
export function ownCall(originPlugin: unknown, agentId: unknown, tool: unknown, taskId: unknown, stoppingNow: ReadonlySet<string>): boolean {
  if (!isMain(agentId)) return false
  return originPlugin === PLUGIN || (tool === 'TaskStop' && stoppingNow.has(String(taskId)))
}

/** Is this tool call a fork's the runner holds? */
export function heldFork(forks: ReadonlyMap<string, unknown>, agentId: unknown): boolean {
  return typeof agentId === 'string' && forks.has(agentId)
}

type Name = 'clear' | 'exit' | 'compact'
type Left = { id: string | null; why: string }
type ShellReport = { stopped: string[]; left: Left[]; complete: boolean }

/** A Stop or SubagentStop input's `background_tasks`: with no call in flight it replaces
 *  the list and clears the mark; else it changes nothing. */
function noteTasks(list: unknown): void {
  if (!Array.isArray(list) || inflight.size > 0) return
  tasks = list
    .filter(t => t !== null && typeof t === 'object' && typeof (t as Json).id === 'string' && STOPPABLE.has(String((t as Json).type)))
    .map(t => ({ id: (t as Json).id as string, type: String((t as Json).type) }))
  tasksMarked = false
}

/** Step 2: may every listed shell be stopped? `$.tool.check` must answer `allow` for each.
 *  No list, or an empty one, is no refusal. */
async function mayStop($: Dollar): Promise<boolean> {
  const list = tasks ?? []
  const checks = Promise.all(list.map(async t => {
    try {
      return (await $.tool.check({ tool: 'TaskStop', input: { task_id: t.id } })).decision === 'allow'
    } catch (err) {
      log($, `the TaskStop check for ${t.id} failed: ${String(err)}`)
      return false
    }
  }))
  const verdicts = await Promise.race([checks, after<boolean[]>($, SHELL_STOP_MS)])
  return verdicts !== undefined && verdicts.every(v => v)
}

/** Stops one task through `TaskStop`, by `deadline` at the latest: stopped, left with why,
 *  or null when the call says it had already ended. */
async function stopOne($: Dollar, id: string, deadline: Promise<undefined>): Promise<{ stopped: string } | { left: Left } | null> {
  stopping.add(id)
  const call = $.tool.call({ tool: 'TaskStop', task_id: id }).then(
    r => ({ r: r as { deny?: string; isError?: boolean; text?: string } }),
    err => ({ err }),
  )
  try {
    const x = await Promise.race([call, deadline])
    if (x === undefined) return { left: { id, why: 'timeout' } }
    if ('err' in x) return { left: { id, why: String(x.err) } }
    const r = x.r
    if (typeof r.deny === 'string') return { left: { id, why: 'denied' } }
    if (r.isError === true) {
      const text = typeof r.text === 'string' && r.text !== '' ? r.text : 'TaskStop failed'
      return ENDED.test(text) ? null : { left: { id, why: text } }
    }
    return { stopped: id }
  } finally {
    // A call still out at the deadline keeps its id until it returns.
    void call.finally(() => stopping.delete(id))
  }
}

/** Step 4: stops what the list names, once the command has taken effect. The mark is read
 *  here, as the stop begins. */
async function stopShells($: Dollar, name: Name): Promise<ShellReport> {
  const complete = tasks !== null && !tasksMarked
  const list = tasks ?? []
  const report: ShellReport = { stopped: [], left: [], complete }
  if (name === 'clear' && hello?.stopAfterClear === false) {
    for (const t of list) report.left.push({ id: t.id, why: NOT_STOPPED_AFTER_CLEAR })
  } else {
    const deadline = after<undefined>($, SHELL_STOP_MS) as Promise<undefined>
    for (const x of await Promise.all(list.map(t => stopOne($, t.id, deadline)))) {
      if (x === null) continue
      if ('stopped' in x) report.stopped.push(x.stopped)
      else report.left.push(x.left)
    }
  }
  if (!complete) report.left.push({ id: null, why: UNLISTED })
  return report
}

async function command($: Dollar, request: string, name: Name, stopShellsToo: boolean): Promise<void> {
  const done = (fields: Json) => void report($, 'command.done', { request, reason: null, new_session_id: null, ...fields })
  if (!(await gateLoaded($))) {
    done({ state: 'refused', reason: 'unsupported' })
    return
  }
  if (stopShellsToo && !(await mayStop($))) {
    done({ state: 'refused', reason: 'unsupported' })
    return
  }
  try {
    await $.state.set(COMMAND, { request, name, sock: hello!.sock })
  } catch (err) {
    done({ state: 'failed', reason: `the command's mark was not written: ${String(err)}` })
    return
  }
  let text: string | null = null
  let error: string | null = null
  ownCommands += 1
  try {
    try {
      text = (await $.command.run({ command: name })).text ?? null
    } catch (err) {
      error = String(err)
    }
    // The gate's withdrawal is the command's own answer, one line naming the reason.
    const withdrawn = text === null ? null : GATE_DROP.exec(text)
    if (error !== null) {
      done({ state: 'failed', reason: error })
    } else if (withdrawn) {
      done({ state: 'refused', reason: withdrawn[1] ?? 'gone' })
    } else {
      // The command took effect: only now are the shells stopped.
      const shells = stopShellsToo ? await stopShells($, name) : undefined
      const sessionId = await sessionIdOf($)
      done({ state: 'ran', new_session_id: sessionId, ...(shells === undefined ? {} : { shells }) })
    }
  } finally {
    ownCommands -= 1
  }
  void $.state.set(COMMAND, null).catch(() => {})
}

/** A row's text, its text blocks joined. */
function rowText(message: unknown): string {
  const content = (message as { content?: unknown } | null)?.content
  if (typeof content === 'string') return content
  if (!Array.isArray(content)) return ''
  return content.map(b => (b !== null && typeof b === 'object' && typeof (b as Json).text === 'string' ? (b as Json).text as string : '')).join('\n')
}

/** Does this `door: "command"` row mark the list? Every one does, but for the rows of the
 *  runner's own command, which starts no shell; a `!` command's row always does. */
function commandRowMarks(message: unknown): boolean {
  return ownCommands === 0 || BASH_ROW.test(rowText(message))
}

async function onLine($: Dollar, line: string): Promise<void> {
  let m: Json
  try {
    const v = JSON.parse(line)
    if (v === null || typeof v !== 'object') throw new Error('not an object')
    m = v as Json
  } catch {
    log($, `the endpoint wrote a line that is not a JSON object: ${line.slice(0, 120)}`)
    return
  }
  const op = m.op
  if (op === 'failed') {
    endpointEnded($, `it could not start: ${String(m.error)}`)
    return
  }
  if (op === 'hello') {
    const sock = str(m.mod_sock)
    if (hello !== undefined || sock === undefined) return
    if (m.leg !== LEG) {
      endpointEnded($, `it speaks leg ${String(m.leg)}, the runner leg ${LEG}`)
      return
    }
    const sessionId = await sessionIdOf($)
    const kept = await keptSession($, sessionId)
    // The session report goes first, ahead of anything queued before the line came.
    let land: () => void = () => {}
    const landed = new Promise<void>(resolve => { land = resolve })
    const fields: Json = { session_id: sessionId, mod_version: MOD_VERSION, can: RUNNER_CAN }
    if (typeof kept?.transcript_path === 'string' && kept.transcript_path !== '') fields.transcript_path = kept.transcript_path
    const carried = turnOpen === null && typeof kept?.turn_id === 'string' && kept.turn_id !== '' ? kept.turn_id : null
    if (carried !== null) {
      turnOpen = carried
      fields.turn_id = carried
      $.clock.after(CARRY_RECHECK_MS, () => { void recheckCarry($, sessionId, carried) })
    }
    queue.unshift({ kind: 'session', fields, seq: 0, landed, land })
    hello = { sock, sessionReported: landed, stopWaitMs: num(m.stop_wait_ms, 2000), listenWaitMs: num(m.listen_wait_ms, 2000), firstReadyWaitMs: num(m.first_ready_wait_ms, num(m.listen_wait_ms, 2000)), firstReadyAsked: false, promptWaitMs: num(m.prompt_wait_ms, num(m.listen_wait_ms, 2000)), stopAfterClear: m.stop_after_clear !== false, afterToolWaitMs: num(m.after_tool_wait_ms, AFTER_TOOL_WAIT_MS), afterToolIo: toolNames(m.after_tool_io) }
    if (typeof m.moxi_command === 'string' && absoluteCommand(m.moxi_command, onWindows($))) {
      try {
        await $.command.register({ name: RELAUNCH, description: 'Restart this session from its handoff', immediate: true })
        hello.moxiCommand = m.moxi_command
      } catch (err) {
        log($, `/${RELAUNCH} could not register: ${String(err)}`)
      }
    }
    await registerTypedCommands($, m.typed_commands)
    if (m.guards !== undefined) takeTable($, m.guards, m)
    if (m.floors !== undefined) takeFloors($, m.floors)
    helloSeen()
    void pump($)
    void writeSock($).catch(err => log($, `the mod.sock path was not written: ${String(err)}`))
    return
  }
  if (hello === undefined) return
  if (op === 'guards') {
    takeTable($, m.table, m)
    return
  }
  if (op === 'floors') {
    takeFloors($, m.rows)
    return
  }
  if (op === 'stream') {
    streamOn = m.on === true
    return
  }
  const delivery = str(m.delivery)
  const nonce = str(m.nonce)
  if (op === 'submit' && delivery !== undefined) {
    if (nonce === undefined || nonce === '') {
      // Without a nonce the gate would drop the prompt: submit nothing, say so.
      void report($, 'submit.close', { delivery, end: 'fail', reason: 'the submit line carries no window nonce' })
    } else {
      const note = str(m.note)
      const stands = note === undefined ? undefined : await heldNote($, delivery, note)
      if (stands === 'carried') {
        // A new submit means the endpoint closed the last window, as at openWindow.
        if (win !== null) {
          stopTimer(win)
          win = null
        }
        log($, `held steer ${delivery} needs no turn of its own: another request carried its note`)
        void report($, 'submit.close', { delivery, end: 'carried', reason: null })
      } else if (stands === 'gone') {
        log($, `held steer ${delivery}'s note is gone from the messages; its text is the prompt`)
        await openWindow($, delivery, note ?? '', nonce)
      } else {
        await openWindow($, delivery, str(m.text) ?? '', nonce, note)
      }
    }
  } else if (op === 'append' && delivery !== undefined) {
    await append($, delivery, str(m.text) ?? '')
  } else if (op === 'live') {
    await live($, m.ask)
  } else if (op === 'agents') {
    await agentList($, m.ask)
  } else if (op === 'fork' && delivery !== undefined) {
    void runFork(forkEngine($), held, delivery, str(m.text) ?? '', roundWaitMs(m.round_timeout_ms), { name: str(m.name), fresh: m.fresh === true, dropNotice: m.drop_notice === true, tools: Array.isArray(m.tool_list) ? m.tool_list.filter((t): t is string => typeof t === 'string') : undefined, model: str(m.model) }).catch(err => log($, `fork ${delivery} failed: ${String(err)}`))
  } else if (op === 'fork.continue' && delivery !== undefined && str(m.agent_id) !== undefined && m.agent_id !== '') {
    void runRound(forkEngine($), held, delivery, m.agent_id as string, str(m.text) ?? '', roundWaitMs(m.round_timeout_ms), { dropNotice: m.drop_notice === true, tools: Array.isArray(m.tool_list) ? m.tool_list.filter((t): t is string => typeof t === 'string') : undefined }).catch(err => log($, `fork round ${delivery} failed: ${String(err)}`))
  } else if (op === 'fork.cancel' && str(m.agent_id) !== undefined && m.agent_id !== '') {
    void cancelFork($, held, m.agent_id as string)
  } else if (op === 'recent') {
    await recentTurns($, m.ask, num(m.count, 0))
  } else if (op === 'reply') {
    await replyText($, m.ask)
  } else if (op === 'cancel' && str(m.request) !== undefined) {
    await cancelTurn($, m.request as string, str(m.turn_id))
  } else if (op === 'command' && str(m.request) !== undefined && (m.name === 'clear' || m.name === 'exit' || m.name === 'compact')) {
    await command($, m.request as string, m.name, m.stop_shells === true && m.name !== 'exit')
  } else {
    log($, `the endpoint wrote an op the runner does not take: ${String(op)}`)
  }
}

function endpointEnded($: Dollar, why: string): void {
  if (ended) return
  ended = true
  log($, `the endpoint ended: ${why}`)
  for (const f of held.values()) f.gate?.decide('failed')
  dropQueue()
  if (win !== null) {
    const w = win
    w.closed = true
    stopTimer(w)
    win = null
  }
  void $.state.set(ENDPOINT, null).catch(() => {})
  void $.state.set(COMMAND, null).catch(() => {})
  helloSeen()
}

/** Whether `path` is written in Windows' absolute form: a drive letter and a slash of
 *  either kind, or two backslashes first. */
export function windowsForm(path: string): boolean {
  return /^[A-Za-z]:[\\/]/.test(path) || path.startsWith('\\\\')
}

/** Whether `path` is absolute on the system the runner runs on: in Windows' form there
 *  (`windows`), else starting with `/`. */
export function absoluteCommand(path: string, windows: boolean): boolean {
  return windows ? windowsForm(path) : path.startsWith('/')
}

/** Whether this runner runs on Windows, by the form of its own root. */
function onWindows($: Dollar): boolean {
  return windowsForm($.plugin.root)
}

/** How long a ready, or a headless call, waits for the endpoint's first line. */
export function helloWaitMs(windows: boolean): number {
  return windows ? HELLO_WAIT_WINDOWS_MS : HELLO_WAIT_MS
}

/** Whether session.end asks the endpoint to settle its report: on Windows only, and not
 *  for a reason after which nothing is owed. */
export function settlesAtEnd(reason: unknown, windows: boolean): boolean {
  return windows && !(typeof reason === 'string' && END_GOES_ON.has(reason))
}

/** `--claude-pid N` from `CLAUDE_PID`, on Windows only; none when it is not a pid or
 *  cannot be read. */
async function claudePidArgs($: Dollar): Promise<string[]> {
  if (!onWindows($)) return []
  let pid: string | undefined
  try {
    pid = (await $.process.hookEnv()).CLAUDE_PID
  } catch (err) {
    log($, `CLAUDE_PID was not read: ${String(err)}; the endpoint takes its parent for Claude Code`)
    return []
  }
  if (pid === undefined || !/^[1-9][0-9]*$/.test(pid)) {
    log($, `CLAUDE_PID is ${JSON.stringify(pid ?? null)}, not a pid; the endpoint takes its parent for Claude Code`)
    return []
  }
  return ['--claude-pid', pid]
}

/** session.end on Windows: the endpoint settles a report the session holds, and answers.
 *  Posted outside the queue, ahead of it; waited for at most `boundMs`. */
async function settleAtEnd($: Dollar, reason: string, boundMs: number): Promise<void> {
  if (hello === undefined || ended) return
  const t0 = performance.now()
  const sent = post($, hello.sock, '/report/session-end', { reason }).catch(err => {
    log($, `/report/session-end failed: ${String(err)}`)
    return null
  })
  const answer = await Promise.race([sent, after<Json>($, boundMs)])
  const took = Math.round(performance.now() - t0)
  const said = answer === undefined ? `no answer within ${Math.round(boundMs)} ms` : answer === null ? 'failed' : `settled ${String(answer.settled)}`
  log($, `session.end (${reason}): the report the session holds: ${said}, after ${took} ms of ${Math.round(boundMs)} ms`)
}

async function readArgv($: Dollar): Promise<string[] | undefined> {
  // The launch's own name for the endpoint wins. Set but not absolute is no endpoint: the
  // file beside the plugin may name another environment's command. A `$.env.get` that
  // throws says nothing about whether the variable is set; it counts as unset, and the
  // file is read.
  let named: string | undefined
  try {
    named = await $.env.get('MOXI_TURNS_ENDPOINT')
  } catch {
    named = undefined
  }
  if (named !== undefined) {
    if (!absoluteCommand(named, onWindows($))) {
      log($, `no endpoint: MOXI_TURNS_ENDPOINT is ${JSON.stringify(named)}, not an absolute command`)
      return undefined
    }
    return [named]
  }
  const read = await readEndpointDoc($)
  if (read === 'failed') {
    log($, `no endpoint: ${$.plugin.root}/endpoint.json is missing or not JSON (run turns' setup)`)
    return undefined
  }
  const d = (read.doc ?? {}) as Json
  const argv = Array.isArray(d.argv) ? d.argv : typeof d.command === 'string' ? [d.command] : undefined
  if (argv === undefined || argv.length === 0 || !argv.every(a => typeof a === 'string') || !absoluteCommand(argv[0] as string, onWindows($))) {
    log($, 'no endpoint: endpoint.json names no absolute command')
    return undefined
  }
  return argv as string[]
}

/** `endpoint.json` beside this plugin, read and parsed once per module load. */
function readEndpointDoc($: Dollar): Promise<{ doc: unknown } | 'failed'> {
  endpointDoc ??= (async () => {
    try {
      return { doc: JSON.parse(await $.fs.read(`${$.plugin.root}/endpoint.json`)) as unknown }
    } catch {
      return 'failed' as const
    }
  })()
  return endpointDoc
}

/** The record's facts as the runner keeps them, or null when it lacks one as a boolean. */
export function parseLastTable(v: unknown): LastTable | null {
  if (v === null || typeof v !== 'object' || Array.isArray(v)) return null
  const d = v as Json
  if (typeof d.removal !== 'boolean' || typeof d.no_nested_agents !== 'boolean' || typeof d.ask_step !== 'boolean') return null
  return { removal: d.removal, noNestedAgents: d.no_nested_agents, askStep: d.ask_step }
}

/** Read the record of the last table: its path from `MOXI_TURNS_GUARDS_SEEN`, else from
 *  `guards_seen` in `endpoint.json`. Null when there is none to use. Never throws. */
async function readLastTable($: Dollar): Promise<LastTable | null> {
  let path: string | undefined
  try {
    path = await $.env.get('MOXI_TURNS_GUARDS_SEEN')
  } catch {
    path = undefined
  }
  if (path === undefined || path === '') {
    const read = await readEndpointDoc($)
    const named = read === 'failed' ? undefined : ((read.doc ?? {}) as Json).guards_seen
    path = typeof named === 'string' && named !== '' ? named : undefined
  }
  if (path === undefined) {
    log($, 'no record of the last guard table is named; before a table, every guard counts as on')
    return null
  }
  let doc: unknown
  try {
    doc = JSON.parse(await $.fs.read(path))
  } catch {
    log($, `the record of the last guard table at ${path} is missing or not JSON; before a table, every guard counts as on`)
    return null
  }
  const facts = parseLastTable(doc)
  if (facts === null) log($, `the record of the last guard table at ${path} lacks a fact; before a table, every guard counts as on`)
  return facts
}

async function spawn($: Dollar): Promise<void> {
  if (spawned) return
  spawned = true
  const command = await readArgv($)
  if (command === undefined) {
    endpointEnded($, 'no endpoint command')
    return
  }
  // The endpoint compares the runner file this session loaded, named as its own argument;
  // a headless session's endpoint leaves question mode out of its table.
  const pluginFile = `${$.plugin.root}/hooks/register.ts`
  const argv = [...command, '--plugin-file', pluginFile, ...await claudePidArgs($), ...(headless === true ? [HEADLESS] : [])]
  void (async () => {
    let buf = ''
    try {
      const child = $.process.spawn({ argv })
      for (;;) {
        const x = await child.next()
        if (x.done) {
          endpointEnded($, `exited ${JSON.stringify(x.value)}`)
          break
        }
        const { stream, text } = x.value
        if (stream !== 'stdout') continue
        buf += text
        let i: number
        while ((i = buf.indexOf('\n')) >= 0) {
          const line = buf.slice(0, i)
          buf = buf.slice(i + 1)
          if (line.trim() !== '') void onLine($, line)
        }
      }
    } catch (err) {
      endpointEnded($, `could not run: ${String(err)}`)
    }
  })()
}

/** The decision, at the first session.start, in one step: headless only when
 *  `isInteractive` is false. It sets `headless`, keeps the value as it came
 *  (`isInteractive`), settles the hold's promise and takes `missed`, which it returns. */
function takeDecision($: Dollar, carried: unknown): ReadyFacts | null {
  headless = carried === false
  isInteractive = carried
  decided()
  const took = missed
  missed = null
  if (typeof carried !== 'boolean') {
    const named = carried === undefined ? 'nothing' : JSON.stringify(carried)
    log($, `session.start carried no boolean isInteractive (${named}); the session counts as interactive`)
  }
  if (headless) log($, 'session.start says the session is not interactive: a headless endpoint, with no question mode')
  return took
}

/** Whether a SessionStart before the decision ends its hold at once: only with the switch
 *  on, and only for an entrypoint that starts with `sdk-`. No value never skips. */
export function skipsHold(entrypoint: string | undefined, options: { switchOn: boolean }): boolean {
  return options.switchOn && typeof entrypoint === 'string' && entrypoint.startsWith('sdk-')
}

/** `CLAUDE_CODE_ENTRYPOINT`, or undefined when unset or when the read throws. */
async function readEntrypoint($: Dollar): Promise<string | undefined> {
  try {
    return await $.env.get('CLAUDE_CODE_ENTRYPOINT')
  } catch {
    return undefined
  }
}

/** A SessionStart before the decision holds for it, at most DECIDE_WAIT_MS. The outcome is
 *  fixed in one step: `decided` when the decision came first, `ran-out` when the bound did,
 *  and that same step records `facts` as `missed`. With `skip` that step runs at once, with
 *  no timer. */
function hold($: Dollar, facts: ReadyFacts, options: { skip: boolean }): Promise<'decided' | 'ran-out'> {
  return new Promise(resolve => {
    let done = false
    const end = (): void => {
      if (done) return
      done = true
      if (headless !== undefined) return resolve('decided')
      missed = facts
      resolve('ran-out')
    }
    if (headless !== undefined || options.skip) return end()
    void decidedP.then(end)
    $.clock.after(DECIDE_WAIT_MS, end)
  })
}

/** How many times a write to the session record is tried when another write lands
 *  between its read and its write. */
const SESSION_TRIES = 3

/** The session record when it is `sessionId`'s, else null (the session record, above). */
async function keptSession($: Dollar, sessionId: string | null): Promise<MoxiTurnsSession | null> {
  if (sessionId === null || sessionId === '') return null
  try {
    const kept = (await $.state.get(SESSION)).value
    return kept !== undefined && kept !== null && kept.session_id === sessionId ? kept : null
  } catch (err) {
    log($, `the session record was not read: ${String(err)}`)
    return null
  }
}

/** Write `fields` into the session record of `sessionId`: the record's other fields stay
 *  when it is that session's, and it starts over when it is another's or there is none.
 *  Compare-and-set, tried again when another write landed first; a write that fails is
 *  logged, never thrown. */
export async function keepInSession($: Dollar, sessionId: string, fields: Omit<Partial<MoxiTurnsSession>, 'session_id'>): Promise<void> {
  try {
    for (let i = 0; i < SESSION_TRIES; i++) {
      const held = await $.state.get(SESSION)
      const base = held.value !== undefined && held.value !== null && held.value.session_id === sessionId ? held.value : { session_id: sessionId }
      const written = await $.state.set(SESSION, { ...base, ...fields, session_id: sessionId }, { ifVersion: held.version })
      if (written.isSet) return
    }
    log($, `the session record was not written: other writes kept landing first`)
  } catch (err) {
    log($, `the session record was not written: ${String(err)}`)
  }
}

/** Keep a ready's transcript path in the session record (above), with the open main
 *  turn's id while one is open: a compaction inside a turn may have emptied the record. */
async function keepRecord($: Dollar, facts: ReadyFacts): Promise<void> {
  const sessionId = str(facts.session_id)
  const transcriptPath = str(facts.transcript_path)
  if (!sessionId || !transcriptPath) return
  await keepInSession($, sessionId, turnOpen === null ? { transcript_path: transcriptPath } : { transcript_path: transcriptPath, turn_id: turnOpen })
}

/** The carry's re-check (the session record, above): a carried turn the record no longer
 *  holds is dropped and reported `turn.uncarried`. */
async function recheckCarry($: Dollar, sessionId: string | null, carried: string): Promise<void> {
  if (turnOpen !== carried) return
  const kept = await keptSession($, sessionId)
  if (turnOpen !== carried || kept?.turn_id === carried) return
  turnOpen = null
  log($, `the carried turn ${carried} is no longer in the session record; it is not open`)
  void report($, 'turn.uncarried', { turn_id: carried })
}

/** The session id, or null when it cannot be read. */
async function sessionIdOf($: Dollar): Promise<string | null> {
  try {
    return await $.session.id()
  } catch {
    return null
  }
}

/** The ready: keep its transcript path, wait at most 2 s for the first line, 12 s on Windows (not when the endpoint has ended), write
 *  the mod.sock path again, and ask the listeners: the first ask of the endpoint's life
 *  that is not late within `first_ready_wait_ms`, every other within `listen_wait_ms`. Their answer (undefined when the ask
 *  missed its bound), or null when no ask was made: no first line, or the endpoint ended. */
async function ready($: Dollar, facts: ReadyFacts, late = false): Promise<Json | undefined | null> {
  await keepRecord($, facts)
  if (hello === undefined && !ended) await Promise.race([helloP, after($, helloWaitMs(onWindows($)))])
  if (hello === undefined || ended) return null
  // A /clear empties $.state (and a resume or compaction may): the mod.sock path is
  // written again at every ready, for the gate.
  await writeSock($).catch(err => log($, `the mod.sock path was not written: ${String(err)}`))
  // A new session's context is not known until its first reading.
  contextTokens = null
  const body: Json = { event: 'ready', source: facts.source ?? null, session_id: facts.session_id, transcript_path: facts.transcript_path || null }
  // Claude Code's word on whether a person is at the prompt, as it came; the endpoint judges it.
  if (isInteractive !== undefined) body.is_interactive = isInteractive
  if (late) body.late = true
  const first = !late && !hello.firstReadyAsked
  if (first) hello.firstReadyAsked = true
  return contextAsk($, body, (first ? hello.firstReadyWaitMs : hello.listenWaitMs) + MARGIN_MS)
}

/** SessionStart's ready, made at session.start for a SessionStart whose hold ran out. The
 *  ask says it is late; the answer's context has nowhere to go and is dropped. */
async function lateReady($: Dollar, facts: ReadyFacts): Promise<void> {
  if ((await ready($, facts, true)) === null) return
  log($, `the ready context was dropped: SessionStart ran out its ${DECIDE_WAIT_MS / 1000} s hold before session.start`)
}

const withContext = <R extends { additionalContext?: string[] }>(r: R, context: unknown): R =>
  typeof context === 'string' && context !== '' ? { ...r, additionalContext: [...(r.additionalContext ?? []), context] } : r

// -- the guards ----------------------------------------------------------------------------

const escapeRe = (s: string): string => s.replace(/[.*+?^${}()|[\]\\/-]/g, '\\$&')

/** A tool-name pattern as a regex over the whole name: `*` any run, the rest literal. */
export function globRegex(pattern: string): RegExp {
  return new RegExp(`^${pattern.split('*').map(escapeRe).join('.*')}$`)
}

/** The break line of a guard that let its call through unchecked. */
export const breakLine = (id: string, why: string): string => `[turns] guard ${id} could not check this call (${why}); it ran unchecked.`
/** The refusal of a call whose broken guard declared `on_error` deny. */
export const breakDeny = (id: string, why: string): string => `turns could not check this call with guard ${id} (${why})`
/** The break lines the model reads for `broken`: a `logOnly` entry's break goes to the log. */
function breakLines($: Dollar, broken: readonly Guard[], why: (g: Guard) => string): string[] {
  const out: string[] = []
  for (const g of broken) {
    if (g.logOnly) log($, `guard ${g.id} could not check this call (${why(g)}); it ran unchecked`)
    else out.push(breakLine(g.id, why(g)))
  }
  return out
}

/** One table entry as the leg gives it, ready to match; null when it is not one. */
export function parseGuard(v: unknown): Guard | null {
  if (v === null || typeof v !== 'object' || Array.isArray(v)) return null
  const d = v as Json
  const id = str(d.id)
  if (id === undefined || id === '' || !Array.isArray(d.calls) || !d.calls.every(p => typeof p === 'string')) return null
  if (d.who !== 'any' && d.who !== 'main' && d.who !== 'agents') return null
  const match: [string, RegExp][] = []
  let bad: string | null = null
  if (d.match !== null && d.match !== undefined) {
    if (typeof d.match !== 'object' || Array.isArray(d.match)) return null
    const flags = d.match_flags === 'i' ? 'i' : ''
    for (const [field, source] of Object.entries(d.match as Json)) {
      if (typeof source !== 'string') return null
      try {
        match.push([field, new RegExp(source, flags)])
      } catch (err) {
        bad ??= `its match on ${field} does not compile here: ${String(err)}`
      }
    }
  }
  return {
    id,
    calls: (d.calls as string[]).map(globRegex),
    who: d.who,
    match,
    judge: d.judge === true,
    deny: str(d.deny) ?? '',
    wantsPrompts: Array.isArray(d.wants) && d.wants.includes('prompts'),
    onError: d.on_error === 'deny' ? 'deny' : 'allow',
    deadlineMs: num(d.deadline_ms, GUARD_DEADLINE_MS),
    step: d.step === 'ask' ? 'ask' : 'call',
    bad,
    logOnly: d.log_only === true,
  }
}

/** The table a `guards` field or line holds; entries that are not entries are left out. */
export function parseTable(v: unknown): Guard[] | null {
  if (!Array.isArray(v)) return null
  const out: Guard[] = []
  for (const item of v) {
    const g = parseGuard(item)
    if (g !== null) out.push(g)
  }
  return out
}

/** Take a table and what its line `m` says of it: `guards_ok` (missing: true) and
 *  `stand_in` (missing: none). In a headless session question mode's entry, which an older
 *  endpoint may send, is dropped: nobody is at the keyboard. */
function takeTable($: Dollar, v: unknown, m: Json): void {
  const table = parseTable(v)
  if (table === null) {
    log($, 'the endpoint sent a guard table that is not a list; the last one stays')
    return
  }
  if (Array.isArray(v) && table.length !== v.length) log($, `${v.length - table.length} guard entries were not entries and are left out`)
  for (const g of table) if (g.bad !== null) log($, `guard ${g.id}: ${g.bad}`)
  guards = headless === true ? table.filter(g => g.id !== QUESTION_MODE_ID) : table
  tableSeen = true
  guardsOk = m.guards_ok !== false
  standIn = parseStandIn(m.stand_in)
  toolListStandIn = Array.isArray(m.stand_in) && m.stand_in.includes('tool_list')
  runLimitStandIn = Array.isArray(m.stand_in) && m.stand_in.includes('run_limit')
  if (!guardsOk) log($, "the endpoint's table was made while turns' config didn't read; the three guards refuse by the record until a table made from a config that reads comes")
  const named = standInNames(standIn)
  if (named.length > 0) log($, `the endpoint names stand-ins for ${named.join(', ')}: a guard that is on didn't load`)
}

/** A line's `stand_in` as the facts it names; anything but a list names none. */
export function parseStandIn(v: unknown): LastTable {
  const names = Array.isArray(v) ? v : []
  return { removal: names.includes('removal'), noNestedAgents: names.includes('no_nested_agents'), askStep: names.includes('ask_step') }
}

const standInNames = (f: LastTable): string[] => [
  ...(f.removal ? ['removal'] : []), ...(f.noNestedAgents ? ['no_nested_agents'] : []), ...(f.askStep ? ['ask_step'] : []),
]

/** Whether the runner holds a table made from a config that reads. */
const tableGood = (): boolean => tableSeen && guardsOk

/** Is this call refused because no table made from a config that reads has come? Only an
 *  `AskUserQuestion` call, before such a table, in a session not known to be headless:
 *  question mode may be on, and nothing can check the call. */
export function noTableRefuses(tool: unknown, seen: boolean, headlessNow: boolean | undefined): boolean {
  return !seen && headlessNow !== true && tool === QUESTION_TOOL
}

/** The refusal of a tool call before a table made from a config that reads (`seen`
 *  false), or null: question mode's (`noTableRefuses`, never in a headless session), then
 *  no-nested-agents' and the removal guard's, each when `last` says that guard was on or
 *  there is no record (`last` null). */
export function noTableDeny(tool: unknown, agentId: unknown, input: Json, seen: boolean, headlessNow: boolean | undefined, last: LastTable | null): string | null {
  if (seen) return null
  if (noTableRefuses(tool, seen, headlessNow)) return NO_TABLE_DENY
  return coverDeny(tool, agentId, input, last ?? ALL_ON)
}

/** The cover rules of removal and no-nested-agents, for the facts `facts` holds: a
 *  subagent's `Agent` or `Task` call, and a `Bash` call whose `command` matches
 *  REMOVAL_MATCH. The refusal, or null. */
export function coverDeny(tool: unknown, agentId: unknown, input: Json, facts: LastTable): string | null {
  if (typeof tool === 'string' && AGENT_TOOLS.has(tool) && !isMain(agentId) && facts.noNestedAgents) return NO_TABLE_NESTED_DENY
  if (tool === 'Bash' && typeof input.command === 'string' && REMOVAL_RE.test(input.command) && facts.removal) return NO_TABLE_REMOVAL_DENY
  return null
}

/** The refusal of a permission ask before a table made from a config that reads, or
 *  null: the ask-step cover rule (`coverAskDeny`) when `last` says an ask-step guard was
 *  on or there is no record. */
export function noTableAskDeny(e: Json, seen: boolean, headlessNow: boolean | undefined, last: LastTable | null): string | null {
  if (seen) return null
  return coverAskDeny(e, last ?? ALL_ON)
}

/** The ask step's cover rule: an ask in `bypassPermissions` mode other than the plan
 *  tools', when `facts` holds `askStep`. The refusal, or null. */
export function coverAskDeny(e: Json, facts: LastTable): string | null {
  if (e.permission_mode !== 'bypassPermissions' || PLAN_TOOLS.has(String(e.tool_name))) return null
  return facts.askStep ? NO_TABLE_ASK_DENY : null
}

/** Whether this session's launch stamped the tool-list guard (`MOXI_TURNS_TOOLS` or
 *  `MOXI_TURNS_REFUSE`), read once at the first session.start; blank values count as
 *  unset. */
let toolListGuardStamped = false
/** Whether `MOXI_TURNS_TOOLS` is a valid tool list naming `command:moxi turns report`. */
let reportCommandListed = false
/** Whether this session's launch stamped a run limit (`MOXI_TURNS_RUN_LIMIT`), read once
 *  at the first session.start. A stamped session fails closed until its table holds
 *  `turns.run-limit`. */
let runLimitStamped = false

/** Whether `value`, the stamp's read, stamps a tool list: text that is not blank. */
export function toolListStamped(value: unknown): boolean {
  return typeof value === 'string' && value.trim() !== ''
}

function validToolEntry(entry: unknown): entry is string {
  if (typeof entry !== 'string') return false
  if (TOOL_KINDS.has(entry)) return true
  return entry.startsWith('command:') && entry.slice(8).trim() !== ''
}

/** Whether `value` is a valid `MOXI_TURNS_TOOLS` stamp listing `command:moxi turns report`. */
export function toolsListReport(value: unknown): boolean {
  if (!toolListStamped(value)) return false
  try {
    const data = JSON.parse(value as string) as unknown
    if (data === null || typeof data !== 'object' || Array.isArray(data)) return false
    const d = data as Json
    if (!Array.isArray(d.list) || !d.list.every(validToolEntry)) return false
    if (d.dir !== undefined && d.dir !== null && typeof d.dir !== 'string') return false
    return d.list.includes(REPORT_COMMAND)
  } catch {
    return false
  }
}

/** Whether a call is a reporting child's `moxi turns report` command with one safe quoted argument. */
export function isReportCommand(tool: unknown, input: Json): boolean {
  if (tool !== 'Bash') return false
  if (input.run_in_background || (input.timeout !== undefined && input.timeout !== null)) return false
  return typeof input.command === 'string' && REPORT_COMMAND_RE.test(input.command)
}

/** Read the tool-list guard's admit-list and parent-refusal stamps. A read that throws
 *  counts both as unset and is logged: the endpoint's own reading still names the
 *  stand-in. Never throws. */
async function readToolsStamp($: Dollar): Promise<{ stamped: boolean; reportListed: boolean }> {
  try {
    const [tools, refusals] = await Promise.all([
      $.env.get('MOXI_TURNS_TOOLS'),
      $.env.get('MOXI_TURNS_REFUSE'),
    ])
    return {
      stamped: toolListStamped(tools) || toolListStamped(refusals),
      reportListed: toolsListReport(tools),
    }
  } catch (err) {
    log($, `the tool-list stamp could not be read: ${String(err)}`)
    return { stamped: false, reportListed: false }
  }
}

/** Read the run-limit stamp. A read that throws counts as unset and is logged. */
async function readRunLimitStamp($: Dollar): Promise<boolean> {
  try {
    return toolListStamped(await $.env.get('MOXI_TURNS_RUN_LIMIT'))
  } catch (err) {
    log($, `the run-limit stamp could not be read: ${String(err)}`)
    return false
  }
}

/** The tool-list stand-in: in a session stamped with a tool list, every call is refused
 *  while no table has come, while the table holds no tool-list entry, and while the line
 *  names its stand-in (`toolListStandIn`). The refusal, or null. */
export function toolListDeny(stamped: boolean, seen: boolean, table: readonly Guard[], named: boolean): string | null {
  if (!stamped) return null
  if (!seen || named || !table.some(g => g.id === TOOL_LIST_ID)) return NO_TOOL_LIST_DENY
  return null
}

/** The run-limit stand-in: in a session stamped with a run limit (or while a line names
 *  `run_limit`), every call other than a reporting child's listed safe `moxi turns report`
 *  command is refused while no table has come, while the table holds no run-limit entry,
 *  and while the line names its stand-in (`runLimitStandIn`). The refusal, or null. */
export function runLimitDeny(
  stamped: boolean,
  seen: boolean,
  table: readonly Guard[],
  named: boolean,
  tool: unknown = undefined,
  input: Json = {},
  reportListed: boolean = false,
): string | null {
  if (!stamped && !named) return null
  if (reportListed && isReportCommand(tool, input)) return null
  if (!seen || named || !table.some(g => g.id === RUN_LIMIT_ID)) return NO_RUN_LIMIT_DENY
  return null
}

/** Tell the endpoint that the run-limit stand-in refused a call of this session, once a
 *  session: it marks the session, as turns marks every run-limit refusal. Only once a
 *  table has come, so a refusal while the endpoint starts marks nothing. A post that
 *  fails is logged and sent again at the next such refusal. Never throws. */
async function tellRunLimitRefused($: Dollar): Promise<void> {
  if (hello === undefined || ended) return
  const sessionId = await sessionIdOf($)
  if (sessionId === null || sessionId === runLimitToldFor) return
  runLimitToldFor = sessionId
  try {
    await post($, hello.sock, '/run-limit/refused', { session_id: sessionId })
  } catch (err) {
    if (runLimitToldFor === sessionId) runLimitToldFor = null
    log($, `the run-limit refusal was not sent: ${String(err)}`)
  }
}

/** What refuses a call before its table decides, now: the tool-list stand-in, the
 *  run-limit stand-in, then the pre-table rule while no table made from a config that
 *  reads is held, else the stand-ins the last line named. */
function earlyDenyNow(tool: unknown, agentId: unknown, input: Json): string | null {
  const listed = toolListDeny(toolListGuardStamped, tableSeen, guards, toolListStandIn)
  if (listed !== null) return listed
  const limited = runLimitDeny(runLimitStamped, tableSeen, guards, runLimitStandIn, tool, input, reportCommandListed)
  if (limited !== null) return limited
  if (!tableGood()) return noTableDeny(tool, agentId, input, false, headless, lastTable)
  return coverDeny(tool, agentId, input, standIn)
}

function earlyAskDenyNow(e: Json): string | null {
  if (!tableGood()) return noTableAskDeny(e, false, headless, lastTable)
  return coverAskDeny(e, standIn)
}

/** `early` again once the endpoint's first line has come, when the pre-table rule refused
 *  in a headless session: such a run's first call often comes at once, so it waits for
 *  that line at most `helloWaitMs`. No wait once the endpoint has ended, or has sent its
 *  first line. */
async function afterHello<T>($: Dollar, early: () => T | null): Promise<T | null> {
  const d = early()
  if (d === null || headless !== true || hello !== undefined || ended) return d
  await Promise.race([helloP, after($, helloWaitMs(onWindows($)))])
  return early()
}

/** What the table says of one call. */
export type Decision = {
  /** The entries that cover it, in table order. */
  covering: Guard[]
  /** The first covering data-only entry: it refuses with no trip. */
  deny: Guard | null
  /** The covering judge entries, asked on /ask/guard when no data-only entry refuses. */
  ask: Guard[]
  /** Entries whose patterns and `who` take the call but whose `match` can't run here. */
  broken: Guard[]
}

const isMain = (agentId: unknown): boolean => agentId === undefined || agentId === null || agentId === ''

export function decide(table: readonly Guard[], tool: string, agentId: unknown, input: Json, step: 'call' | 'ask' = 'call'): Decision {
  const d: Decision = { covering: [], deny: null, ask: [], broken: [] }
  const main = isMain(agentId)
  for (const g of table) {
    if (g.step !== step) continue
    if (!g.calls.some(r => r.test(tool))) continue
    if ((g.who === 'main' && !main) || (g.who === 'agents' && main)) continue
    if (g.bad !== null) {
      d.broken.push(g)
      continue
    }
    if (!g.match.every(([field, re]) => field === '*' ? anyString(input, re) : typeof input[field] === 'string' && re.test(input[field] as string))) continue
    d.covering.push(g)
    if (!g.judge) d.deny ??= g
    else d.ask.push(g)
  }
  return d
}

/** Whether `re` finds a string in `value`, through object values and array items. */
function anyString(value: unknown, re: RegExp): boolean {
  const pending: unknown[] = [value]
  const seen = new Set<object>()
  while (pending.length > 0) {
    const item = pending.pop()
    if (typeof item === 'string') {
      if (re.test(item)) return true
      continue
    }
    if (item === null || typeof item !== 'object' || seen.has(item)) continue
    seen.add(item)
    pending.push(...(Array.isArray(item) ? item : Object.values(item as Json)))
  }
  return false
}

/** A call's input: its envelope less the keys that are no argument of the tool. */
function inputOf(e: Json): Json {
  const out: Json = {}
  for (const [k, v] of Object.entries(e)) if (!NOT_INPUT.has(k)) out[k] = v
  return out
}

/** Would the catch refuse this call? Only when a covering (or broken) entry declared
 *  `on_error` deny; a table it can't read refuses when any entry did. */
export function catchRefuses(table: readonly Guard[], e: Json): boolean {
  try {
    const d = decide(table, String(e.tool), e.agentId, inputOf(e))
    return [...d.covering, ...d.broken].some(g => g.onError === 'deny')
  } catch {
    return table.some(g => g.step === 'call' && g.onError === 'deny')
  }
}

/** Would the tool.call catch refuse this call, counting a fork agent's own tool-list
 *  guard? As `catchRefuses` over the session table plus that agent's synthetic entry. */
export function catchRefusesFork(table: readonly Guard[], e: Json): boolean {
  const synth = forkToolGuard(e.agentId)
  return catchRefuses(synth === null ? table : [...table, synth], e)
}

/** A permission ask's tool input: the hook input's `tool_input` when it is an object. */
export function askInput(e: Json): Json {
  const v = e.tool_input
  return v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Json) : {}
}

/** Would the ask hook's catch refuse this ask? As `catchRefuses`, by the `ask` entries. */
export function catchRefusesAsk(table: readonly Guard[], e: Json): boolean {
  try {
    const d = decide(table, String(e.tool_name), e.agent_id, askInput(e), 'ask')
    return [...d.covering, ...d.broken].some(g => g.onError === 'deny')
  } catch {
    return table.some(g => g.step === 'ask' && g.onError === 'deny')
  }
}

type Trip = { answer: Json } | { why: string }

/** The directory the hook's call runs in, or undefined when the read fails. */
async function callCwd($: Dollar): Promise<string | undefined> {
  try {
    const cwd: unknown = await $.session.cwd()
    return typeof cwd === 'string' && cwd !== '' ? cwd : undefined
  } catch {
    return undefined
  }
}

/** One /ask/guard trip, bounded by `boundMs` on the plugin's own timer. The call's `cwd` is
 *  read first, inside the bound; it is left out when the read fails. */
async function guardTrip($: Dollar, body: { call: Json; guards: string[]; step?: 'ask' }, boundMs: number): Promise<Trip> {
  if (hello === undefined || ended) return { why: "turns' endpoint is not running" }
  const sock = hello.sock
  const given = typeof body.call.cwd === 'string' && body.call.cwd !== ''
  const sent = (given ? Promise.resolve(undefined) : callCwd($)).then(cwd => {
    if (cwd !== undefined) body.call.cwd = cwd
    return post($, sock, '/ask/guard', body)
  }).then(
    (answer): Trip => ({ answer }),
    (err): Trip => ({ why: `the trip failed: ${String(err)}` }),
  )
  const late = after<Trip>($, boundMs).then((): Trip => ({ why: `no answer within ${boundMs} ms` }))
  return Promise.race([sent, late])
}

const texts = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string' && x !== '') : [])

/** What the guards say before the tool runs: a refusal, or the lines for after it. */
async function judge($: Dollar, w: Watch, e: Json, d: Decision): Promise<{ deny: string } | { lines: string[] }> {
  if (d.deny !== null) return { deny: d.deny.deny !== '' ? d.deny.deny : `guard ${d.deny.id} refused this call` }
  const badWhy = (g: Guard): string => g.bad ?? 'its match does not compile here'
  const denied = d.broken.find(g => g.onError === 'deny')
  if (denied !== undefined) return { deny: breakDeny(denied.id, badWhy(denied)) }
  const late = breakLines($, d.broken, badWhy)
  if (d.ask.length === 0) return { lines: late }
  const boundMs = Math.max(...d.ask.map(g => g.deadlineMs)) + MARGIN_MS
  const call: Json = { tool: e.tool, tool_use_id: e.tool_use_id, input: inputOf(e), agentId: isMain(e.agentId) ? null : e.agentId }
  if (d.ask.some(g => g.wantsPrompts)) call.prompts = turnPrompts.map(p => ({ origin: p.origin, text: p.text }))
  const t0 = performance.now()
  const trip = await guardTrip($, { call, guards: d.ask.map(g => g.id) }, boundMs)
  const ms = performance.now() - t0
  w.away += ms
  sample($, 'guard', ms)
  if ('why' in trip) {
    const denies = d.ask.find(g => g.onError === 'deny')
    if (denies !== undefined) return { deny: breakDeny(denies.id, trip.why) }
    const why = trip.why
    return { lines: [...breakLines($, d.ask, () => why), ...late] }
  }
  const deny = trip.answer.deny
  if (typeof deny === 'string' && deny !== '') return { deny }
  return { lines: [...texts(trip.answer.lines), ...texts(trip.answer.broken), ...late] }
}

/** What the ask-step guards say of a permission ask: the deny message, or null to leave
 *  the ask to Claude Code. Nothing here approves an ask. */
async function judgeAsk($: Dollar, w: Watch, e: Json, d: Decision): Promise<string | null> {
  if (d.deny !== null) return d.deny.deny !== '' ? d.deny.deny : `guard ${d.deny.id} refused this call`
  for (const g of d.broken) if (g.onError === 'deny') return breakDeny(g.id, g.bad ?? 'its match does not compile here')
  if (d.ask.length === 0) return null
  const boundMs = Math.max(...d.ask.map(g => g.deadlineMs)) + MARGIN_MS
  const call: Json = {
    tool: e.tool_name,
    input: askInput(e),
    agentId: isMain(e.agent_id) ? null : e.agent_id,
    permission_mode: typeof e.permission_mode === 'string' ? e.permission_mode : null,
    transcript_path: typeof e.transcript_path === 'string' && e.transcript_path !== '' ? e.transcript_path : null,
  }
  if (typeof e.cwd === 'string' && e.cwd !== '') call.cwd = e.cwd
  if (d.ask.some(g => g.wantsPrompts)) call.prompts = turnPrompts.map(p => ({ origin: p.origin, text: p.text }))
  const t0 = performance.now()
  const trip = await guardTrip($, { call, guards: d.ask.map(g => g.id), step: 'ask' }, boundMs)
  const ms = performance.now() - t0
  w.away += ms
  sample($, 'guard', ms)
  if ('why' in trip) {
    const denies = d.ask.find(g => g.onError === 'deny')
    return denies !== undefined ? breakDeny(denies.id, trip.why) : null
  }
  const deny = trip.answer.deny
  return typeof deny === 'string' && deny !== '' ? deny : null
}

/** The tool's result with `lines` added to what the model reads after it; a refusal as is. */
function withLines<R extends { deny?: unknown; context?: readonly string[] }>(r: R, lines: string[]): R {
  if (lines.length === 0 || r === null || typeof r !== 'object' || r.deny !== undefined) return r
  return { ...r, context: [...(r.context ?? []), ...lines] }
}

// -- after-tool and usage ------------------------------------------------------------------

/** The floors a `floors` field or line holds: each row id with a whole number of tokens. */
export function parseFloors(v: unknown): Record<string, number> | null {
  if (v === null || typeof v !== 'object' || Array.isArray(v)) return null
  const out: Record<string, number> = {}
  for (const [id, n] of Object.entries(v as Json)) if (typeof n === 'number' && Number.isFinite(n)) out[id] = Math.max(0, n)
  return out
}

function takeFloors($: Dollar, v: unknown): void {
  const parsed = parseFloors(v)
  if (parsed === null) {
    log($, 'the endpoint sent floors that are not a map; the last ones stay')
    return
  }
  floors = parsed
}

/** The tool names an `after_tool_io` field holds; anything but a list of strings: none. */
export function toolNames(v: unknown): ReadonlySet<string> {
  return new Set(Array.isArray(v) ? v.filter((t): t is string => typeof t === 'string') : [])
}

/** The after-tool ask's body for a call of a tool whose input and result the rows get: with
 *  `tool_input` and `tool_response` when the body fits `maxBytes`, else with neither and
 *  `tool_io_dropped`. */
export function withToolIo(call: Json, rows: string[], input: Json, response: unknown, maxBytes: number): Json {
  const full = { call: { ...call, tool_input: input, tool_response: response }, rows }
  let bytes: number
  try {
    bytes = new TextEncoder().encode(JSON.stringify(full)).length
  } catch {
    bytes = Infinity
  }
  return bytes <= maxBytes ? full : { call: { ...call, tool_io_dropped: true }, rows }
}

/** The after-tool rows a call reaches: every row for an agent's call or an unknown
 *  context; on the main loop, the rows whose floor the context has reached. */
export function afterRows(table: Readonly<Record<string, number>>, agentId: unknown, tokens: number | null): string[] {
  const ids = Object.keys(table)
  if (!isMain(agentId) || tokens === null) return ids
  return ids.filter(id => tokens >= (table[id] ?? 0))
}

/** The after-tool rows' text for a call that ran, or none. Never throws. */
async function afterTool($: Dollar, w: Watch, e: Json, r: unknown): Promise<string[]> {
  try {
    if (hello === undefined || ended || r === null || typeof r !== 'object' || (r as Json).deny !== undefined) return []
    const rows = afterRows(floors, e.agentId, contextTokens)
    if (rows.length === 0) return []
    const call: Json = { tool: e.tool, tool_use_id: e.tool_use_id, agentId: isMain(e.agentId) ? null : e.agentId, is_error: (r as Json).isError === true }
    const body = hello.afterToolIo.has(String(e.tool))
      ? withToolIo(call, rows, inputOf(e), (r as Json).result, MAX_BODY_BYTES - IO_MARGIN_BYTES)
      : { call, rows }
    const t0 = performance.now()
    const answer = await ask($, '/ask/after-tool', body, hello.afterToolWaitMs + MARGIN_MS)
    const ms = performance.now() - t0
    w.away += ms
    sample($, 'after-tool', ms)
    const text = answer?.context
    return typeof text === 'string' && text !== '' ? [text] : []
  } catch (err) {
    log($, `after-tool: ${String(err)}`)
    return []
  }
}

/** A usage reading as Claude gave it, less the context's `breakdown`. */
export function usageOf(reading: Json): Json {
  const out: Json = { ...reading }
  delete out.changed
  const context = out.context
  if (context !== null && typeof context === 'object' && !Array.isArray(context)) {
    const c = { ...(context as Json) }
    delete c.breakdown
    out.context = c
  }
  return out
}

/** Keeps the context's tokens from a reading; absent tokens leave what was known. */
function noteContext(reading: Json): void {
  const tokens = (reading.context as Json | undefined)?.tokens
  if (typeof tokens === 'number' && Number.isFinite(tokens)) contextTokens = tokens
}

/** One line of `text`, bounded to 1000 characters. */
function oneLine(text: unknown): string | null {
  if (typeof text !== 'string') return null
  const line = text.split('\n').map(s => s.trim()).find(s => s !== '') ?? '' // noqa: MX7 -- a line of error text, not a stamp
  return line === '' ? null : line.slice(0, 1000) // noqa: MX7 -- a bound on error text, not a stamp
}

/** The latest stated reset among windows at or over 100%, as ISO 8601, else null. */
function syntheticReset(reading: Json): string | null {
  const limits = reading.rateLimits
  if (!Array.isArray(limits)) return null
  let best: string | null = null
  let bestAt = -Infinity
  for (const entry of limits) {
    if (entry === null || typeof entry !== 'object' || Array.isArray(entry)) continue
    const e = entry as Json
    const used = typeof e.percentUsed === 'number' ? e.percentUsed : typeof e.percent === 'number' ? e.percent : null
    if (used === null || used < 100) continue
    const raw = e.resetsAt
    if (typeof raw !== 'string' && typeof raw !== 'number') continue
    const at = typeof raw === 'number' ? raw * (raw < 1e12 ? 1000 : 1) : Date.parse(raw)
    if (!Number.isFinite(at)) continue
    if (at > bestAt) { bestAt = at; best = new Date(at).toISOString() } // noqa: MX7 -- a stored machine stamp on the report wire
  }
  return best
}

/** Posts a reading on /report/usage, not waited for. */
function postUsage($: Dollar, reading: Json): void {
  if (hello === undefined || ended) return
  void ask($, '/report/usage', { usage: usageOf(reading) }, REPORT_WAIT_MS)
}

// -- cancel --------------------------------------------------------------------------------

/** End the running main-loop turn `turnId` and no other: `$.turn.abort` when it is the turn
 *  held open, and `cancel.done` says how it went. A turn that ended, or another one, is
 *  refused with nothing aborted. */
export async function cancelTurn($: Dollar, request: string, turnId: string | undefined): Promise<void> {
  if (turnId === undefined || turnOpen !== turnId) {
    const reason = turnOpen === null ? 'no turn is running' : `turn ${String(turnId)} is not the running turn`
    void report($, 'cancel.done', { request, state: 'refused', reason })
    return
  }
  try {
    await $.turn.abort({ turnId })
    void report($, 'cancel.done', { request, state: 'cancelled', reason: null })
  } catch (err) {
    void report($, 'cancel.done', { request, state: 'refused', reason: String(err) })
  }
}

// -- the reply stream ------------------------------------------------------------------------

/** What a main-loop step's stream tells the endpoint: its text, gathered for at most
 *  `STEP_EVERY_MS`, and each tool call's start by the tool's name. Thinking and a tool's
 *  input are never sent. `flush` posts the text gathered so far. */
export type StepTap = { see: (chunk: unknown) => void; flush: () => void }

export function stepTap($: Dollar, turnId: string): StepTap {
  let text = ''
  let timer: { cancel: () => void } | null = null
  const send = (fields: Json): void => {
    const body = { turn_id: turnId, ...fields }
    stepPosts = stepPosts.then(async () => { await ask($, '/report/step', body, REPORT_WAIT_MS) })
  }
  const flush = (): void => {
    timer?.cancel()
    timer = null
    if (text === '') return
    send({ text })
    text = ''
  }
  return {
    see: chunk => {
      if (!streamOn || ended || chunk === null || typeof chunk !== 'object') return
      const c = chunk as Json
      if (c.kind === 'text' && typeof c.text === 'string' && c.text !== '') {
        text += c.text
        if (timer === null) timer = $.clock.after(STEP_EVERY_MS, flush)
      } else if (c.kind === 'tool' && typeof c.name === 'string' && c.name !== '') {
        flush()
        send({ tool: c.name })
      }
    },
    flush,
  }
}

/** `chain`'s chunks, each passed on unchanged after `see` saw it, and its result. A stop
 *  from the consumer stops `chain` too. */
export async function* tapped<T, R>(chain: AsyncIterable<T>, see: (chunk: T) => void): AsyncGenerator<T, R> {
  const it = chain[Symbol.asyncIterator]() as AsyncIterator<T, R>
  let done = false
  try {
    for (;;) {
      const r = await it.next()
      if (r.done === true) {
        done = true
        return r.value
      }
      see(r.value)
      yield r.value
    }
  } finally {
    if (!done) await it.return?.()
  }
}

// -- the prompt list -----------------------------------------------------------------------

/** A prompt leaves the waiting set (once its turn has started, or it entered none). */
function unwait(p: Seen): void {
  const i = waiting.indexOf(p)
  if (i >= 0) waiting.splice(i, 1)
}

/** A prompt that entered no turn leaves the waiting set and the list. */
function forget(p: Seen): void {
  unwait(p)
  const i = turnPrompts.indexOf(p)
  if (i >= 0) turnPrompts.splice(i, 1)
}

/** The origin of the prompt whose classic.UserPromptSubmit runs now, inside its
 *  `prompt.submit` hook's `next(e)`: the prompt in flight with the same text, else the
 *  only one in flight; while one of the runner's own submits is in flight, a text match
 *  only. Null when none ties. */
export function originOf(text: unknown): string | null {
  return inFlightOf(text)?.origin ?? null
}

/** The prompt `originOf` names the origin of. */
function inFlightOf(text: unknown): Seen | undefined {
  const live = waiting.filter(p => p.inFlight)
  return live.filter(p => p.text === text).at(-1) ?? (ownSubmits === 0 && live.length === 1 ? live[0] : undefined)
}

/** A main turn starts: its list is the one waiting prompt the runner can tie to it.
 *  Returns whether that prompt is one the endpoint's `prompt` was asked for. */
function openList(text: string): boolean {
  const same = waiting.filter(p => p.text === text)
  // Two with the same text: the one still in flight (the turn may be starting inside its
  // `next(e)`), then the latest.
  let chosen = [...same].reverse().find(p => p.inFlight) ?? same.at(-1)
  if (chosen === undefined && ownSubmits === 0) chosen = waiting.filter(p => p.turnId === null).at(-1)
  turnPrompts = chosen === undefined ? [] : [chosen]
  waiting = []
  return chosen?.asked === true
}

/** Turns' commands pass through submission hooks without an endpoint prompt. */
function ownCommand(name: string | undefined): boolean {
  return name === GATE || name === PREVIOUS || (name === RELAUNCH && hello?.moxiCommand !== undefined) ||
    (name !== undefined && typedCommands.has(name))
}

async function registerTypedCommands($: Dollar, entries: unknown): Promise<void> {
  if (!Array.isArray(entries)) return
  for (const entry of entries) {
    if (entry === null || typeof entry !== 'object') continue
    const { name, description, argument_hint: argumentHint } = entry as Json
    if (typeof name !== 'string' || typeof description !== 'string' || typeof argumentHint !== 'string') continue
    try {
      await $.command.register({ name, description, argumentHint, immediate: true })
      typedCommands.add(name)
    } catch (err) {
      log($, `/${name} could not register: ${String(err)}`)
    }
  }
}

async function runTypedCommand($: Dollar, name: string, args: string, origin: string | undefined) {
  const display = (text: string) => ({ text, isTextDisplayOnly: true as const })
  if (origin !== 'composer') return display(`Type /${name} at this session's terminal.`)
  const endpoint = hello
  const failed = display(`/${name} could not get an answer from turns.`)
  if (endpoint === undefined || ended) return failed

  // The same timer bounds session lookup, the start request and every poll.
  let open = true
  let expire: () => void = () => {}
  const expired = new Promise<typeof failed>(resolve => {
    expire = () => {
      open = false
      resolve(display(`/${name} did not answer within 20 s.`))
    }
  })
  const timer = $.clock.after(TYPED_COMMAND_WAIT_MS, expire)
  const run = async () => {
    const [sessionId, cwd] = await Promise.all([sessionIdOf($), callCwd($), endpoint.sessionReported])
    if (!open || ended || !sessionId) return failed
    const { request } = await post($, endpoint.sock, TYPED_COMMAND_PATH, { name, args, origin, session_id: sessionId, cwd })
    if (typeof request !== 'number' || !Number.isSafeInteger(request)) return failed
    while (open && !ended) {
      const answer = await post($, endpoint.sock, TYPED_COMMAND_PATH, { request })
      if (answer.pending === true) continue
      if (typeof answer.text === 'string') return { ...display(answer.text), context: texts(answer.context) }
      return failed
    }
    return failed
  }
  try {
    return await Promise.race([expired, run()])
  } catch (err) {
    log($, `/${name} failed: ${String(err)}`)
    return failed
  } finally {
    open = false
    timer.cancel()
  }
}

const NEW_LAUNCHER = "/relaunch needs a version of Moxi's launcher that supports this command."
const UNREADABLE_LAUNCHER_ANSWER = "Moxi's launcher returned an unreadable answer."
const RELAUNCH_HOLDS = 'A draft in the prompt box or a pane in scroll mode holds the restart. Sending a line of your own takes back the request.'

async function askRelaunch($: Dollar, origin: string | undefined, args: string): Promise<string> {
  if (origin !== 'composer') return "Type /relaunch at this session's terminal."
  if (args.trim() !== '') return 'Type /relaunch without arguments.'
  const askedAt = Date.now() / 1000
  const moxiCommand = hello?.moxiCommand
  if (moxiCommand === undefined) return NEW_LAUNCHER
  const sessionId = await sessionIdOf($)
  if (!sessionId || ended) return 'The restart was not hurried. Turns could not identify this session.'
  let result
  try {
    result = await $.process.run(
      [moxiCommand, 'launcher', 'relaunch', '--self', '--dry-run', '--json'],
      { timeoutMs: RELAUNCH_PROBE_MS },
    )
  } catch {
    return "Moxi's launcher did not answer in time."
  }
  if (result.exitCode === 2) return NEW_LAUNCHER
  if (result.exitCode !== 0) return result.stderr.trim() || UNREADABLE_LAUNCHER_ANSWER
  let probe: Json
  try {
    probe = JSON.parse(result.stdout)
  } catch {
    return UNREADABLE_LAUNCHER_ANSWER
  }
  if (probe?.outcome !== 'dry-run' || typeof probe.run_open !== 'boolean') return UNREADABLE_LAUNCHER_ANSWER
  const expiresAt = (Date.now() + REPORT_WAIT_MS) / 1000
  const answer = await Promise.race([
    report($, 'relaunch.asked', {
      origin, session_id: sessionId, asked_at: askedAt, expires_at: expiresAt,
      prompt_agent: !probe.run_open,
    }),
    after<Json>($, REPORT_WAIT_MS),
  ])
  if (answer?.taken === false && typeof answer.reason === 'string') return `The restart was not hurried because ${answer.reason}.`
  if (answer?.taken !== true) return 'Turns did not confirm that it received the restart request.'
  const next = probe.run_open ? 'The session will restart once its turn is over.' :
    'The agent will prepare the handoff. The session will restart once its turn is over.'
  return `${next} ${RELAUNCH_HOLDS}`
}

export const register: Register = on => {
  on('command.run', { command: RELAUNCH }, async ($, e, next) => {
    if (hello?.moxiCommand === undefined) return next(e)
    return { text: await askRelaunch($, e.origin?.kind, e.args) }
  })

  on('command.run', async ($, e, next) => {
    const name = e.command.toLowerCase()
    if (!typedCommands.has(name)) return next(e)
    return runTypedCommand($, name, e.args, e.origin?.kind)
  })

  on('session.start', async ($, e, next) => {
    const hook = watch()
    try {
      const first = headless === undefined
      const took = first ? takeDecision($, (e as Json).isInteractive) : null
      // Read once, beside the endpoint's spawn; a call before it ends counts as no record.
      const reading = first ? Promise.all([
        readLastTable($).then(t => { lastTable = t }),
        readToolsStamp($).then(t => { toolListGuardStamped = t.stamped; reportCommandListed = t.reportListed }),
        readRunLimitStamp($).then(t => { runLimitStamped = t }),
      ]) : undefined
      // Spawned before `next`, so the endpoint's start overlaps the session's.
      await spawn($)
      await reading
      // Claude Code awaits the first session.start before the first prompt, so the late
      // ready lands before turn one.
      if (took !== null) await lateReady($, took)
      return behind(hook, performance.now(), await next(e))
    } finally {
      timeHook($, 'session.start', hook)
    }
  })

  on('classic.SessionStart', async ($, e, next) => {
    const hook = watch()
    try {
      if (e.agent_id !== undefined) return behind(hook, performance.now(), await next(e))
      turnPromptText = ''
      const facts = { source: e.source, session_id: e.session_id, transcript_path: e.transcript_path }
      if (headless === undefined) {
        // Read before the hold, never inside the step that ends it.
        const entrypoint = await readEntrypoint($)
        const skip = skipsHold(entrypoint, { switchOn: SDK_SKIPS_HOLD })
        if (skip) log($, `SessionStart holds for no decision: CLAUDE_CODE_ENTRYPOINT is ${JSON.stringify(entrypoint)}`)
        // A hold that ran out passes with no context, whatever the decision is by now.
        if ((await hold($, facts, { skip })) === 'ran-out') return behind(hook, performance.now(), await next(e))
      }
      if (!spawned) await spawn($)
      const answer = await ready($, facts)
      return withContext(behind(hook, performance.now(), await next(e)), answer?.context)
    } finally {
      timeHook($, 'classic.SessionStart', hook)
    }
  })

  on('classic.UserPromptSubmit', async ($, e, next) => {
    const hook = watch()
    try {
      // The classic hook has the prompt text but no parsed command field.
      const name = /^\s*\/(\S+)/.exec(e.prompt ?? '')?.[1]?.toLowerCase()
      if (e.agent_id !== undefined || hello === undefined || ended || ownCommand(name)) return behind(hook, performance.now(), await next(e))
      const w = win
      // turns' own entry hook: the bound is raised by this ask's bound while it runs.
      if (w !== null && turnOpen === null) arm($, w, IDLE_FAIL_MS + hello.promptWaitMs + MARGIN_MS)
      const seen = inFlightOf(e.prompt)
      if (seen !== undefined) seen.asked = true
      const submitted = hello.moxiCommand === undefined ? {} : { submitted_at: seen?.submittedAt ?? Date.now() / 1000 }
      const answer = await contextAsk($, { event: 'prompt', source: null, session_id: e.session_id, text: e.prompt ?? null, origin: seen?.origin ?? null, opens: turnOpen === null, ...submitted }, hello.promptWaitMs + MARGIN_MS)
      if (w !== null && win === w && turnOpen === null) arm($, w, IDLE_FAIL_MS)
      return withContext(behind(hook, performance.now(), await next(e)), answer?.context)
    } finally {
      timeHook($, 'classic.UserPromptSubmit', hook)
    }
  })

  on('turn.start', async ($, e, next) => {
    const hook = watch()
    try {
      // Only the main loop opens a turn: a subagent's or teammate's start (`agentId`)
      // leaves the open turn and its prompts as they are.
      const prompted = e.agentId === undefined && openList(e.text)
      if (e.agentId !== undefined || ended) return behind(hook, performance.now(), await next(e))
      turnOpen = e.turnId
      turnPromptText = typeof e.text === 'string' ? e.text : ''
      steers = []
      stopFailure = null
      if (pointed !== null && pointed.turnId === null) pointed.turnId = e.turnId
      stopTimer(win)
      // The report is queued before the hook awaits anything: Claude Code may resolve the
      // prompt's submit while this hook runs, and its close must not reach the endpoint
      // before the turn it opened. The record's write goes alongside, and the hook returns
      // once both are done.
      const reported = reportAndWait($, 'turn.start', { turn_id: e.turnId, prompted })
      const sessionId = await sessionIdOf($)
      if (sessionId !== null && sessionId !== '') await keepInSession($, sessionId, { turn_id: e.turnId })
      await reported
      return behind(hook, performance.now(), await next(e))
    } finally {
      timeHook($, 'turn.start', hook)
    }
  })

  on('classic.StopFailure', async ($, e, next) => {
    const hook = watch()
    try {
      if ((e as Json).agent_id === undefined && (e as Json).agentId === undefined) {
        const kind = typeof (e as Json).error === 'string' ? (e as Json).error as string : null
        const details = oneLine((e as Json).error_details ?? (e as Json).errorDetails ?? (e as Json).details ?? (e as Json).last_assistant_message)
        stopFailure = { kind, details }
      }
      return behind(hook, performance.now(), await next(e))
    } finally {
      timeHook($, 'classic.StopFailure', hook)
    }
  })

  on('turn.complete', async ($, e, next) => {
    const hook = watch()
    try {
      if (e.agentId === undefined && e.isAborted) dropMainLoopCalls()
      const lapsedFork = e.agentId === undefined ? undefined : held.get(e.agentId)
      const gate = e.agentId === undefined ? undefined : noteForkEnd(held, e.agentId, e)
      if (lapsedFork?.lapsed === true && e.agentId !== undefined) {
        void report($, 'fork.lost', { delivery: lapsedFork.delivery, reason: 'gone: the fork ended after its round was lost', agent_id: e.agentId })
      }
      if (e.agentId !== undefined) {
        if (gate !== undefined) return behind(hook, performance.now(), await checkedForkTurn(gate, () => next(e)))
        return behind(hook, performance.now(), await next(e))
      }
      turnOpen = null
      asksChange($, () => asks.mainTurnEnded())
      const sessionId = await sessionIdOf($)
      if (sessionId !== null && sessionId !== '') await keepInSession($, sessionId, { turn_id: null })
      if (ended) return behind(hook, performance.now(), await next(e))
      const mine = steers
      steers = []
      for (const delivery of await heldSteers($, mine)) {
        log($, `steer ${delivery} was carried by no request of turn ${e.turnId}; it is held`)
        void report($, 'append.held', { delivery })
      }
      if (pointed !== null && pointed.turnId === e.turnId) {
        const p = pointed
        pointed = null
        if (await noteMissed($, p)) {
          log($, `held steer ${p.delivery}'s note reached no request of turn ${e.turnId}; it is held again`)
          void report($, 'append.held', { delivery: p.delivery })
        }
      }
      const failure = stopFailure
      stopFailure = null
      const synthetic = e.reason === 'error' && (e as Json).usage === undefined
      let resetsAt: string | null = null
      let preReading: Json | null = null
      if (synthetic) {
        try {
          preReading = (await $.session.usage()) as unknown as Json
          resetsAt = syntheticReset(preReading)
        } catch (err) {
          log($, `the synthetic turn's usage was not read: ${String(err)}`)
        }
      }
      const extra: Json = {}
      if (e.reason === 'error') {
        extra.synthetic = synthetic
        if (synthetic) {
          extra.error_kind = failure?.kind ?? null
          extra.error = failure?.details ?? oneLine(e.answer) ?? null
          extra.resets_at = resetsAt
        }
      }
      await reportAndWait($, 'turn.complete', { turn_id: e.turnId, reason: e.reason, is_aborted: e.isAborted, answer: e.answer, ...extra })
      if (win !== null) arm($, win, IDLE_FAIL_MS)
      // A reading at every turn's end, whatever the measures said (the plain call is free).
      try {
        const reading = preReading ?? (await $.session.usage()) as unknown as Json
        noteContext(reading)
        postUsage($, reading)
      } catch (err) {
        log($, `the turn's usage was not read: ${String(err)}`)
      }
      return behind(hook, performance.now(), await next(e))
    } finally {
      timeHook($, 'turn.complete', hook)
    }
  })

  on('classic.Stop', async ($, e, next) => {
    const hook = watch()
    try {
      noteTasks(e.background_tasks)
      if (e.agent_id !== undefined || hello === undefined || ended) return behind(hook, performance.now(), await next(e))
      const facts = {
        turn_id: turnOpen,
        session_id: e.session_id,
        stop_hook_active: e.stop_hook_active,
        task_types: e.background_tasks === undefined ? null : e.background_tasks.map(t => String((t as { type?: unknown }).type ?? 'unknown')),
        crons: e.session_crons === undefined ? null : e.session_crons.length,
      }
      const answer = await ask($, '/ask/stop', facts, hello.stopWaitMs + MARGIN_MS)
      const r = behind(hook, performance.now(), await next(e))
      const reason = answer?.reason
      return typeof reason === 'string' && reason !== '' ? { ...r, block: reason } : r
    } finally {
      timeHook($, 'classic.Stop', hook)
    }
  })

  on('classic.SubagentStop', async ($, e, next) => {
    const hook = watch()
    try {
      noteTasks(e.background_tasks)
      return behind(hook, performance.now(), await next(e))
    } finally {
      timeHook($, 'classic.SubagentStop', hook)
    }
  })

  // Every prompt but the runner's own passes here (a plugin's hooks never see its own
  // submits): the prompt list's steps 1 and 2.
  on('prompt.submit', async ($, e, next) => {
    const hook = watch()
    try {
      const submittedAt = Date.now() / 1000
      if (ownCommand(e.command?.name.toLowerCase())) return behind(hook, performance.now(), await next(e))
      const kind = (e.origin as { kind?: unknown } | undefined)?.kind
      if (await holdCheckedForkNotice(e.text, kind)) {
        log($, 'the notice of a checked child fork is dropped: its report is placed by the endpoint')
        return { drop: 'moxi-turns: a checked child fork notice' }
      }
      if (e.isMeta === true) return behind(hook, performance.now(), await next(e))
      const p: Seen = { origin: typeof kind === 'string' ? kind : null, text: e.text, turnId: e.turnId ?? null, inFlight: true, asked: false, submittedAt }
      waiting.push(p)
      if (p.turnId !== null && p.turnId === turnOpen) turnPrompts.push(p)
      let entered = false
      try {
        const since = performance.now()
        const r = behind(hook, since, await next(e))
        if (r.drop === undefined && typeof r.text === 'string') {
          entered = true
          if (p.turnId !== null) p.text = r.text
          else unwait(p)
        }
        return r
      } finally {
        p.inFlight = false
        if (!entered) forget(p)
      }
    } finally {
      timeHook($, 'prompt.submit', hook)
    }
  })

  // Every loop's tool calls pass here: each one in flight marks the list, and the guards
  // judge it. The hook's time leaves out the tool's own run (`next`) and the guard trip.
  // The runner's own calls (its TaskStop) are never judged and mark nothing; a held
  // fork's calls are judged and get no after-tool ask.
  on('tool.call', async ($, e, next) => {
    const hook = watch()
    const id = e.tool_use_id
    const own = ownCall(next.origin.plugin, e.agentId, e.tool, (e as Json).task_id, stopping)
    const forks = heldFork(held, e.agentId)
    if (!own) {
      inflight.set(id, e.agentId)
      callsNow.set(id, e as Json)
      tasksMarked = true
    }
    try {
      const early = own ? null : await afterHello($, () => earlyDenyNow(e.tool, e.agentId, inputOf(e as Json)))
      if (early !== null) {
        log($, `refused ${e.tool}: ${tableGood() ? 'a stand-in applies' : 'no guard table has come from the endpoint'}`)
        if (early === NO_RUN_LIMIT_DENY && tableSeen) void tellRunLimitRefused($)
        return { deny: early }
      }
      const synth = own ? null : forkToolGuard(e.agentId)
      let d = own ? null : decide(guards, e.tool, e.agentId, inputOf(e as Json))
      if (d !== null && synth !== null && !d.ask.some(g => g.id === TOOL_LIST_ID)) {
        d = { ...d, covering: [...d.covering, synth], ask: [...d.ask, synth] }
      }
      let lines: string[] = []
      if (d !== null && (d.covering.length > 0 || d.broken.length > 0)) {
        const verdict = await judge($, hook, e as Json, d)
        if ('deny' in verdict) return { deny: verdict.deny }
        lines = verdict.lines
      }
      const r = behind(hook, performance.now(), await next(e))
      if (own) return r
      return withLines(r, [...lines, ...(forks ? [] : await afterTool($, hook, e as Json, r))])
    } finally {
      if (!own) {
        inflight.delete(id)
        callsNow.delete(id)
        asksChange($, () => asks.returned(id))
        tasksMarked = true
      }
      timeHook($, 'tool.call', hook)
    }
  }).catch(($, e, next) => {
    // A grace of 1 s: decide at once, with no trip.
    if (next.called) return next(e)
    const own = ownCall(next.origin.plugin, e.agentId, e.tool, (e as Json).task_id, stopping)
    const early = own ? null : earlyDenyNow(e.tool, e.agentId, inputOf(e as Json))
    if (early !== null) return { deny: early }
    if (!own && catchRefusesFork(guards, e as Json)) return { deny: CANNOT_CHECK }
    if (!own) tasksMarked = true
    return next(e)
  })

  // The ask step: a permission ask Claude Code would put to a person, matched against the
  // `ask` entries. A guard here can refuse the ask and never approve it.
  // Each request is kept for the asks (above) from its start, so it counts as judged until
  // it is passed on undecided or decided; keeping it never changes how it is judged.
  on('classic.PermissionRequest', async ($, e, next) => {
    const hook = watch()
    const ev = e as unknown as Json
    const ask = askCame($, ev)
    let passed = false
    try {
      const early = await afterHello($, () => earlyAskDenyNow(ev))
      if (early !== null) {
        log($, `refused the ${String(ev.tool_name)} ask: ${tableGood() ? 'a stand-in applies' : 'no guard table has come from the endpoint'}`)
        return { decision: { behavior: 'deny', message: early } }
      }
      const d = guards.length === 0 ? null : decide(guards, String(ev.tool_name), ev.agent_id, askInput(ev), 'ask')
      if (d !== null && (d.covering.length > 0 || d.broken.length > 0)) {
        const message = await judgeAsk($, hook, ev, d)
        if (message !== null) return { decision: { behavior: 'deny', message } }
      }
      const r = behind(hook, performance.now(), await next(e))
      passed = true
      askAnswered($, ask, ev, r)
      return r
    } finally {
      if (!passed) askDecided($, ask)
      timeHook($, 'ask', hook)
    }
  }).catch(($, e, next) => {
    // A grace of 1 s: decide at once, with no trip.
    if (next.called) return next(e)
    const early = earlyAskDenyNow(e as unknown as Json)
    if (early !== null) return { decision: { behavior: 'deny', message: early } }
    if (catchRefusesAsk(guards, e as unknown as Json)) return { decision: { behavior: 'deny', message: CANNOT_CHECK } }
    return next(e)
  })

  // The engine's measure of the session: the context's tokens for the floors, and the
  // reading for the endpoint when the context or a rate limit moved.
  on('session.measure', async ($, e, next) => {
    const hook = watch()
    try {
      const reading = e as unknown as Json
      noteContext(reading)
      if (e.changed.includes('context') || e.changed.includes('rateLimits')) postUsage($, reading)
      return behind(hook, performance.now(), await next(e))
    } finally {
      timeHook($, 'session.measure', hook)
    }
  })

  // A command the person runs with `!` raises no tool call, even moved to the background:
  // only its rows (door `command`) show it. Each such row marks the list, as a call's
  // start does.
  on('session.append', async ($, e, next) => {
    if (e.door === 'command' && commandRowMarks(e.message)) tasksMarked = true
    return next(e)
  })

  // The session ends: on Windows the endpoint settles the report it holds first (above).
  on('session.end', async ($, e, next) => {
    if (settlesAtEnd(e.reason, onWindows($))) {
      const left = next.budget.remainingMs
      await settleAtEnd($, e.reason, Number.isFinite(left) ? left : SESSION_END_WAIT_MS)
    }
    return next(e)
  })

  // The reply stream: every step passes on unchanged. While a watch wants the stream, a
  // main-loop step's text and its tools' starts go to the endpoint as they come.
  on('turn.step', async function* ($, e, next) {
    const chain = next(e)
    if (e.agentId !== undefined || ended || turnOpen !== e.turnId) return yield* chain
    const tap = stepTap($, e.turnId)
    try {
      return yield* tapped(chain, chunk => tap.see(chunk))
    } finally {
      tap.flush()
    }
  })

  // A turn's abort stops its running tools: the main loop's calls leave the count, so a
  // frame that never returns cannot hold it for good.
  on('turn.abort', async ($, e, next) => {
    dropMainLoopCalls()
    return next(e)
  })

  // Claude Code's state, for the asks (above). Heard through the pattern under a matcher,
  // never by the event's name: a Claude Code without the event refuses a module that names
  // it, and this module holds turns' guards. There nothing is heard, and nothing opens.
  on('session.*', { status: ['busy', 'waiting', 'idle'] } as never, (async ($: Dollar, e: Json, next: (e: Json) => Promise<unknown>) => {
    stateHeard($, e)
    return next(e)
  }) as never)
}

/** The main loop's calls leave the count. Each set the mark as it started, so the mark
 *  stays until a Stop; a turn that made no call leaves the list as it was. */
function dropMainLoopCalls(): void {
  for (const [id, agentId] of inflight) if (agentId === undefined) inflight.delete(id)
}
