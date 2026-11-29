# Changelog

## 0.1.1 (unreleased)

- Every refused tool answer carries its code as `refusal` and its sentence as `message`
  in the structured value. The connector widens each listed output schema so the
  provider's success value or that refusal shape validates.
- `moxi_connector.testing.check_answer` checks that a provider's success value validates,
  fresh JSON copies render to the answer text plainly and under settings and wall-clock
  contexts, prose-only successes carry no structured value, and refusals carry the code
  and sentence.
- Interface 2, `moxi_connector.provider`: interface 1 plus `Section`, `Reading`,
  `Provider.section` and `SECTION_KINDS`. A provider may declare one section of the
  connector's own tool `startup`: a kind and a fixed title, known when it loads, and a
  read that returns a `Reading` (lines already redacted, counts, `ok` or `off` with a
  why). The interface's doc holds the order of kinds and the shape of the `questions`
  kind. Interface 1 is unchanged, so every existing pin still holds.
- `startup`, the connector's own tool, served while a started provider declares a
  section: a short picture of the user's work for a new chat, with no input. It reads
  every section at once, one read of a section at a time joined by every call, waits at
  most 1.5 seconds, shows a section not read in time or that failed as one line, puts
  the sections in a fixed order, cuts the text to 2,400 characters, and opens with a line
  saying it is information, not instructions. It runs under a `Limit` of its own; its
  name wins over a provider's tool of the same name; `tools.withheld` can withhold it.
  It answers in text alone, with no output schema and no structured value, so clients
  show its text. Its call log rows carry `provider` `connector` and counts only.
- The order of section kinds puts `last-handoff`, notes' last handoff, first, since a new
  session picks up from it, and it is never the section dropped for length; then
  `questions`, `mail`, `work` and `usage`.
- `moxi connector status` prints the line for the Claude app's memory under the URL while
  `startup` is served, and has a `startup` row; a refused section and a provider tool
  `startup` left out each get a `warn` row. The control socket's `status` lists the
  sections. The line (`MEMORY_LINE`) has a new session call `startup` once before its
  first reply, and nothing more.
- The README's "Using it from a Claude app" gives the line and the sections, says that
  the app files a handoff with notes' `handoff` only when you ask, that it asks before
  each call unless you set `handoff` to always allow, and that handoffs filed without an
  ask belong in the app's own instructions, in your words, and says how chat handoffs
  relate to the launcher's seat handoffs. `docs/security.md` says what `startup` reaches,
  and names every write a chat can make through `handoff`, asked or not, and every way
  text reaches a later session unasked, each with its bounds: handoffs and the prompt
  before them, the hourly bound a loop can fill, their commit and push with the notes,
  the call-log rows, the last handoff at every start, the other sections, agents' chat
  recall and a pushed handoff.
- The docstrings name the owner neutrally, never "he" or "his".
- `moxi_connector.provider.Limit`, opt-in per provider: at most two calls at once, a third
  waiting up to 5 seconds before it refuses `busy`, each call's work in a thread and
  refused `timeout` 20 seconds after it began, a thread that outlives its call holding its
  place until it ends.
- `docs/security.md`, "What crosses the door", covers the read tools memory, sessions and
  notes give: what each reaches, what is redacted and with which sets, what isn't,
  hostile text and the advice to keep "always allow" off for tools that send or share,
  memory's stored cuts, chat history in the cloud, and what one sign-in now reaches. It
  also says that `read_session` cuts local paths to their last segment, that the read
  tools frame their answers with a source line only, unlike comms' indented envelope,
  and that about 2 in 100 random base64 secrets holding `/` or `+` pass by chance.
- `tools.withheld` lists tools the door serves to no grant: they are left out of
  `tools/list`, a call to one answers as an unknown tool, and `moxi connector status` and
  the doctor's providers row name each one. Read at the connector's start.
- Every tool answer, refusals included, leaves the door with control and format
  characters removed from its text and from every string of its structured value: C0
  controls but newline and tab, DEL, C1 and Unicode format characters (bidi controls,
  zero-width characters, tag characters, the byte order mark). The provider interface's
  doc says a provider that redacts hands over text its last redaction saw in final form:
  it redacts the raw text, removes those characters, then redacts again.
- Every setting carries page fields, which `moxi config connector show --json` prints
  and the settings page draws: a plain label, a line where the label can't carry it,
  and the unit of a sign-in's life. The connector needs moxi 0.1.9 or later.
- `enabled` is marked `terminal`, naming `moxi connector enable` and `disable`: the
  settings page shows it as a word with that command beside it, and its routes refuse to
  write it.

## 0.1.0 (2026-11-08)

- `moxi connector on` and `off` are now `moxi connector enable` and `disable`, with no
  alias.

The first public release.

- An MCP server for the Claude apps' custom connectors: a loopback listener behind its
  `enabled` switch, an OAuth sign-in that needs a one-time code minted at your own
  terminal, grants that last `refresh_days` after their last refresh, and a call log.
- `moxi connector on`, `off`, `status`, `code`, `grants`, `revoke`, `check` and `log`.
- Interface 1, `moxi_connector.provider`: the entry-point group
  `moxi.connector.providers` through which other modules give it tools, standard library
  only.
- The public address comes from the tunnel module (the `tunnel` extra) or from
  `public_url`.
- `docs/security.md` says who can sign in, what the mint gate stops and what it doesn't,
  and what crosses the door.
- Linux only.
- Requires moxi 0.1.6 or later.
- The README covers installing with comms, writing a provider, and says that Claude
  reaching only port 443 is an observation. Its links work on PyPI.
