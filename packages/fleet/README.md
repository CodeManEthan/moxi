# moxi-fleet

Moxi's fleet module makes one session the fleet lead: the session over the other agents on
this machine. You bring the lead work; it hands the work to the agent that owns it or
starts one for it, follows it to its end, and reports back.

A fleet lead gets one block of start context at every start, resume, clear and compaction,
on Claude Code, Codex and OpenCode alike:

- its role, with the lines every lead keeps: work that doesn't depend on other work runs
  in parallel, approved work starts now, and a cold agent is never woken by asking you;
- five task paths, New work, Round, Launch, Decisions and Status, each naming the
  commands it uses;
- the Moxi modules installed here, each in its own words with the skills it ships, the
  ones that are broken, and the ones in the catalogue that aren't installed.

The text is built from what is installed when the session starts. A path's commands and
sentences that need a module you don't have are left out or replaced by a line that
works without it, so the text reads whole on any install. Installing fleet changes no
other session: every session that isn't a lead gets nothing from it, and an entry with
nothing to say takes no start room.

## Install

Python 3.12 or later, and [uv](https://docs.astral.sh/uv/).

```sh
uv tool install moxi
moxi install fleet
```

The first line installs `moxi`, Moxi's core, which provides the `moxi` command; the second
adds fleet with turns. A session reaches fleet through turns, so a harness needs turns'
own setup: see
[turns' README](https://github.com/CodeManEthan/moxi/tree/main/packages/turns). The
repository's README, at [CodeManEthan/moxi](https://github.com/CodeManEthan/moxi), lists
the other modules.

fleet is on turns' default `start.order`, last. If you set `start.order` yourself, add
`fleet` to your list; turns' doctor names an installed module whose start row is off it.

## Launching the fleet lead

A session is the fleet lead when its environment carries `MOXI_FLEET_LEAD=1`.

With the launcher, turn on its `lead_fleet` row: `moxi launcher run --lead-fleet`, or in
a seat of your presets file, a named agent with its project:

```toml
[seat.fleet-lead]
identity = "fleet-lead"   # the name comms' director default already names
home = "my-project"       # the project it starts in: a project key or a path
lead_fleet = true
```

A relaunch or a resume of that launch keeps the row; a fork drops it, so a copy of the
conversation isn't a second lead. Moxi ships no seat for the lead.

`fleet-lead` is the name comms' `policy.directors` ships with, so other agents take the
lead's messages as directives once that name is a standing identity on your machine
(`moxi comms help directive`); comms' doctor says when it isn't.

Without the launcher, set `MOXI_FLEET_LEAD` to `1` yourself in the environment you start
the harness from. A session started from the lead's own shell, such as a `claude -p` it
runs, inherits the variable and reads the lead's text too.

To stop, launch without the row, or run `moxi uninstall fleet`.

## Commands

### Show

    moxi fleet show [--json]

Prints exactly what a fleet lead started here would read at its start, read fresh. With
`--json` it prints one object: `role`, the role and the task paths; `tools`, the tool
list; and `text`, the two joined as the start row joins them.

A module installed during a session shows at the session's next start, resume, clear or
compaction. A module that was broken and has since been repaired reads broken in a
running session until its turns endpoint restarts; `moxi fleet show` reads it fresh.

## Settings

One key, in `CONFIG/fleet/config.toml`, read at each use:

- `launcher_owner`: who a lead sends a blocked relaunch to, named in its start text.
  Empty by default, which reads "the operator". One line of at most 64 characters:
  `moxi config set fleet launcher_owner NAME` refuses a longer one, and a value edited in
  by hand past that reads as empty.

## The text and its size

The role and the paths, with every module present and the longest owner, are at most
3,000 characters. The tool list follows them, one line per module; turns'
`start.limit_chars` bounds the whole, and a cut falls on the end of the tool list first,
so the not-installed line goes before any module's line, and the Broken line, which comes
first, stays.

turns' start count (turns' README, The start count) asks fleet for this text before a
launch, and fleet gives the same text, built by the same function, for a launch whose
`lead_fleet` setting is true, or, where the launch has no such setting, whose environment
carries `MOXI_FLEET_LEAD`; for any other launch it gives nothing.

The text names no person and no particular machine. Your own lines for your lead (who
works on what, your names, your relay) go in your seat's own instructions file, which the
launcher gives the session beside this text.

## Library

`moxi_fleet.api`:

- `LEAD_ENV`, `"MOXI_FLEET_LEAD"`: the variable that makes a session the lead.
- `is_lead(env)`: whether an environment makes its session the lead.
- `parts(env=None)`: the start text in its parts, `role` and `tools`; `text(env=None)`:
  the two joined.

## Dependencies

`moxi`, Moxi's core, whose module scan and catalogue the tool list reads; and
`moxi-turns`, which delivers the start row. fleet imports no other module: it reads each
one's announcement through `moxi.modules`, never its library, but for turns' part type,
`StartPart`, which its start preview takes from `moxi.modules.load("turns",
interface=16)`, and gives nothing without. The launcher's `fleet` extra is the other
side: it offers the `lead_fleet` row.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-fleet-v0.1.0/packages/fleet/LICENSE).
