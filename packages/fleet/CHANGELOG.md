# Changelog

## Unreleased

- The lead's tool list at a start leaves out each installed package that announces a
  line of its own (`START_LINE`), since turns gives that line in its block of package
  lines, and says so in one sentence after the modules it lists: "Packages with a line
  of their own above aren't repeated; moxi modules lists all." A package whose start
  text is off for the session, by the launch or by turns' setting `start.left_out`,
  stays in the list with its summary. This holds for the start row, its preview and the
  text of `moxi_fleet.api.instructions`. fleet asks turns what is off on turns'
  interface 15; with no turns, or one that does not offer it, the list leaves nothing
  out. Where no installed package announces a line the text is unchanged.
  `moxi fleet show` lists every module, and its help says so. `moxi_fleet.api` offers
  the same names, on the same interfaces.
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
