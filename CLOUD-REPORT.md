# B4 build: reply stream and cancel in turns (cloud)

Branch `claude/cloud-build-voi-b4`, base `f621d796121235551e8f5f9aa79fc283b11cc64b`.
The report the brief names `b4-build.md`; here it is this file.

## S1: does every Claude Code version turns supports know `turn.step`?

**Answer: yes. The event goes into `moxi-turns`.** Shown by the published package's code
and changelog, not by running it: no Claude Code was started here.

Which versions turns supports: `claude_setup.PASSED_VERSIONS = ("2.1.296",)`, the
README's line "They have been run against Claude Code 2.1.296; `moxi doctor turns` says
`ok` for that version and warns on any other", and `test_claude_plugins.py`, which pins
no older one. The runner and the gate are loaded on every version (no floor in
`claude_setup`); the only floors in turns are `PANES_CLAUDE = 2.1.351` (`/previous`'s
plugin) and the host's `MIN_CLAUDE = 2.1.332`. So the oldest is 2.1.296.

How it was shown: `npm pack @anthropic-ai/claude-code-linux-x64@2.1.296` (and `@2.1.358`,
npm's `latest`) in the scratch folder, unpacked, the executable bit taken off, and read
with `grep -a`/`dd`. Nothing of it was run.

- 2.1.296's table of hook sites (the object every `on(...)` name is checked against)
  holds `"turn.step":za` beside `"turn.start"`, `"turn.complete"`, `"session.measure"`;
  the list of known events (`..."turn.start":void 0,"turn.step":void 0,"turn.complete":void 0...`)
  holds it as well.
- Its chunk check names the kinds a `turn.step` stream carries: `text {index, text}`,
  `thinking {index, text}`, `tool {index, id, name}`, `input {index, json}`,
  `stop {stopReason, usage}`, `engine {ref}` ("pass engine chunks on unchanged"). The
  event's argument is `{turnId, index, model, effort?, messageCount, agentId?}`; its
  result `{turnId, index, answer, toolUses, serverToolUses?, stopReason, usage}`.
- A plugin bundled in 2.1.296 registers it as an async generator:
  `on('turn.step', async function* ($, e, next) { if (e.agentId !== undefined) return yield* next(e) ... })`.
- The changelog 2.1.296 embeds already speaks of the hook at 2.1.290 ("Added
  `serverToolUses` to the result of a mod's `turn.step` hook"), so it is older than
  every version turns names.
- 2.1.358 holds the same chunk kinds ("known kind (text, thinking, tool, input, stop,
  engine)") and the hook's own messages (`turn.step: a hook answered without the request`).

The repo's own types (`moxi-turns/types/index.d.ts`) declare only the runner's state;
the event types come from Claude Code (`claude-code`), which the repo does not hold.

Owed, as a job on the lead's computer (no harness is started here): a live try, below
under Hand-in.
