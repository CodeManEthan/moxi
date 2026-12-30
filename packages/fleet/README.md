# moxi-fleet

Moxi's fleet module makes one session the fleet lead: the session over the other agents on
this machine. You bring the lead work; it hands the work to the agent that owns it or
starts one for it, follows it to its end, and reports back.

A fleet lead reads:

- its role, with the lines every lead keeps: work that doesn't depend on other work runs
  in parallel, approved work starts now, and a cold agent is never woken by asking you;
- five task paths, New work, Round, Launch, Decisions and Status, each naming the
  commands it uses;
- the Moxi modules installed here, each in its own words with the skills it ships, the
  ones that are broken, and the ones in the catalogue that aren't installed.

Fleet builds the text from the modules installed on your machine. It adapts the path
commands and instructions to the modules you have.

Installing fleet adds text only to the fleet lead. An entry with nothing to say takes
no start room.

## Install

Python 3.12 or later, and [uv](https://docs.astral.sh/uv/).

```sh
uv tool install moxi
moxi install fleet
```

The first line installs `moxi`, Moxi's core, which provides the `moxi` command; the second
adds fleet with turns. For a launch that uses the start row, set up turns for your
harness as described in
[turns' README](https://github.com/CodeManEthan/moxi/tree/main/packages/turns).

The repository's README, at [CodeManEthan/moxi](https://github.com/CodeManEthan/moxi),
lists the other modules.

fleet is on turns' default `start.order`, last. If you set `start.order` yourself, add
`fleet` to your list; turns' doctor names an installed module whose start row is off it.

## Launching the fleet lead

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

### Where the text arrives

On Claude Code, Pi, OpenCode under turns' host, and ACP, the launcher puts fleet's
text before your seat's own instructions. It builds the text at each launch, relaunch
and resume. The text stays with the seat across a clear or compaction. Run
`moxi fleet show` to see modules installed since the last launch.

For Codex under turns' host, the launcher puts the full fleet text before the seat's
own instructions and gives both to the host as developer instructions. If you
type `/clear` in that launch's window, the host sends the saved fleet and seat
text through the new thread's start hook. A named launch needs a comms wrapper
that takes `--instructions-file` to use developer instructions. With an older
wrapper, fleet uses its start row.

Without the launcher, set `MOXI_FLEET_LEAD=1` in the environment you start the harness
from to request fleet's start row. A launch that carries the lead's text with its own
instructions sets `MOXI_FLEET_LEAD=instructions`. Sessions started directly from
that lead's shell inherit the value that leaves the start row silent.

`start_text_off = ["fleet"]` turns off fleet's start row. To turn off delivery through
the launcher's instructions, turn off `lead_fleet`.

To stop, launch without the row, or run `moxi uninstall fleet`.

## Commands

### Show

    moxi fleet show [--json]

Prints exactly what a fleet lead started here would read at its start, read fresh. With
`--json` it prints one object: `role`, the role and the task paths; `tools`, the tool
list; and `text`, the two joined as the start row joins them.

A launch that gets the start row sees newly installed modules the next time its
harness asks turns for start text. A module that was broken and has since been repaired
reads broken in the start row of a running session until its turns endpoint restarts.
`moxi fleet show` reads the installed list on every call.

## Settings

One key, in `CONFIG/fleet/config.toml`, read at each use:

- `launcher_owner`: who a lead sends a blocked relaunch to, named in its start text.
  Empty by default, which reads "the operator". One line of at most 64 characters:
  `moxi config set fleet launcher_owner NAME` refuses a longer one, and a value edited in
  by hand past that reads as empty.

## The text and its size

The role and the paths, with every module present and the longest owner, are at most
3,000 characters. The tool list follows them, one line per module. When the start row
carries the text, turns' `start.limit_chars` applies and a cut falls on the end of the
tool list first. The Not installed line goes before any module's line, and the Broken
line, which comes first, stays.

When the launcher carries the text in its instructions, the start count includes
it under the launcher's instructions. Otherwise, fleet's start preview counts the
start row for a launch with `lead_fleet` on or a session started with
`MOXI_FLEET_LEAD=1`.

The text names no person and no particular machine. Your own lines for your lead (who
works on what, your names, your relay) go in your seat's own instructions file, which the
launcher gives the session beside this text.

## Library

`moxi_fleet.api`:

- `LEAD_ENV`, `"MOXI_FLEET_LEAD"`: the variable that makes a session the lead.
- `LEAD_IN_INSTRUCTIONS`, `"instructions"`: the value that makes the start row and
  its preview silent when the launcher carries the text.
- `instructions(env=None)`: the lead's text with the tool list as of the launch,
  available on interface 2.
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
