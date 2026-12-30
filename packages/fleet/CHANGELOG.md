# Changelog

## Unreleased

- Document where a hosted Codex fleet lead gets its instructions.
- fleet's announcement gains its short line for the Modules page.
- Fleet's start row gives turns the whole tool list and its module rows via
  `PartedText` (interface 21). Turns can remove a summary when it places the package's
  line in the same start and adds one notice where the first summary came out. Modules
  without a line in that start keep their summaries. Older turns versions, the start
  preview, embedded launch instructions and `moxi fleet show` use the whole list.
- fleet's start row carries turns' row option `listed_only`, so the lead's start text
  stays on the switch of turns' `start.order` now that turns asks every other package's
  start row whether listed or not. Update fleet together with turns. A turns that does
  not know the option ignores it and asks by the list, which is the same, and its doctor
  names the option as one it does not know.
- Fleet offers the full lead text to the launcher on interface 2. The start row
  and its preview stay silent when the launcher's instructions carry the text.
- fleet answers turns' start count (the group `moxi.turns.start_previews`, turns'
  interface 16): `moxi_fleet.start.preview` gives the lead's start text, built as the
  start row builds it, for a launch whose `lead_fleet` setting is true or, without that
  setting, whose environment carries `MOXI_FLEET_LEAD`, and nothing for any other.

## 0.1.0 (2026-12-18)

- The package metadata names Linux, macOS and Windows as the systems CI covers.
The first version.

- The fleet lead's start row, registered with turns: a session whose environment carries
  `MOXI_FLEET_LEAD` gets its role, its five task paths (New work, Round, Launch,
  Decisions, Status) and the tool list at every start, resume, clear and compaction, the
  same on every harness. Every other session gets nothing.
- The role and paths are built for the modules installed: a unit that needs a missing
  module is left out or replaced by its stand-in, a sentence's commands are joined from
  the present ones, and every path heading shows. With every module present they are at
  most 3,000 characters.
- The tool list: a Broken line first, then each present module's `SUMMARY` and the
  skills it ships, then the catalogue's modules not installed, last. It imports no
  module's library.
- `moxi fleet show [--json]` prints what a lead started here would read.
- The setting `launcher_owner`, who a blocked relaunch goes to; empty reads "the
  operator". The config check refuses a value over 64 characters or on two lines.
- `moxi_fleet.api`: `LEAD_ENV`, `is_lead`, `parts` and `text`.
