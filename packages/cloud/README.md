# moxi-cloud

Set up a Claude Code cloud session with your chosen Moxi modules and the project's data.

A cloud session runs on a fresh virtual machine with your project's repo cloned. cloud
gives that machine Moxi, the modules you pick, your loadout folder (skills and global
instructions) and, with memory, the project's past sessions. Your data reaches the
session as GitHub repos the session clones: the loadout repo, and a memory export repo
per project.

```sh
moxi cloud script            # paste into the cloud environment's Setup script box
moxi cloud script --env      # paste into its Environment variables box
moxi cloud start --task "fix the failing test"
```

## Commands

| Command | Does |
|---|---|
| `moxi cloud script [--env]` | print the setup script for a cloud environment, the same for every project; `--env` prints the `NAME=value` lines for its Environment variables box instead |
| `moxi cloud start [KEY] [--task TEXT] [--open \| --cli]` | on your machine: get the project's data ready, then print the session link, or with `--cli` run `claude --cloud` |
| `moxi cloud setup` | inside a cloud session: take the script's block out of `CLAUDE.md`, find the attached repos, place loadout, hand the export to memory; safe to run again after attaching a repo |

`start` checks your loadout folder is current on GitHub and names the fix when it isn't
(`moxi loadout push` when loadout's push is on, else the git push, which no secrets scan
checks). It pushes nothing of yours. With memory installed and a `memory_repo` set for
the project, it has memory export the project's past sessions first. The link it
prints opens claude.ai with the project's repo and its data repos cloned. `--open`
opens it in your browser. With a projects `KEY` (needs projects) it works from any
folder; without one it uses the git checkout it runs in.

The project's `origin` remote must name a GitHub repo, in one of these forms:
`https://github.com/<owner>/<name>`, `git@github.com:<owner>/<name>`,
`ssh://git@github.com/<owner>/<name>`, or an SSH host alias whose hostname is
`github.com`.

Other modules start sessions through cloud's interface 1, `moxi_cloud.api`:
`start(*, key=None, root=None, task=None, how="link") -> Started`, which returns every
line the command prints as data and never raises for a case it refuses.

## Where each piece runs

| Piece | Windows | macOS | Linux |
|---|---|---|---|
| `moxi cloud script` | runs | runs | runs |
| `moxi cloud start` | runs; the memory export step says it is skipped (memory runs on Linux and macOS only) | runs | runs |
| `moxi cloud start --open` | runs | runs | runs |
| `moxi cloud start --cli` | runs where `claude` is on `PATH`; with no person at a terminal it needs a pseudo-console (Windows 10 1809 or later) and refuses without one | runs where `claude` is on `PATH` | same as macOS |
| `moxi cloud setup` | refuses: it runs only in a cloud session | refuses | runs in the cloud session's machine |

`start` needs `git` on `PATH` on every system.

## `start --cli` and what it costs

`moxi cloud start --cli --task TEXT` runs `claude --cloud TEXT` in the project's root.
Before it runs, it says what it costs:

- `claude --cloud` takes one repo, so the session starts with the project's repo alone
  and attaches each data repo itself. `moxi cloud setup` in the session names each one
  to attach. Each attach waits for a person to approve it in the session, on claude.ai or
  the Claude app, and an unattended session can expire while it waits.
- The session runs in your default cloud environment (`/remote-env` in Claude Code), not
  the one cloud's `environment` setting names. That environment needs the script
  `moxi cloud script` prints.

Which terminal `claude` gets:

- **Yours**, when a terminal is on stdin and on stdout and the core's agent test finds
  no agent session the run was started in. `claude` runs as if you had typed it: you see
  its checklist and answer its questions, its folder trust question included, and the
  exit code is its own. Nothing bounds it.
- **A private one**, in every other case: an agent's shell, a script, a pipe. `claude`
  runs on a pseudo-terminal cloud opens for that run, and nothing is typed into it.
  When Claude Code asks whether to trust the project's folder, the run ends at once and
  `start` refuses, saying how to trust it: run `claude` in that folder once and answer
  the question yourself. Trusting a folder is your call, so nothing in Moxi answers it.
  The run also ends at `cli_wait_s` and refuses with its last lines, so a question no
  one can see never hangs it.

The agent test is a fence, not proof: it knows only the agents the core names (Claude
Code, Codex and OpenCode). An agent it doesn't know gets your terminal's path, which
has no bound.

## Settings

`moxi config cloud` shows them; `moxi config set cloud KEY VALUE` changes one.

| Key | Default | What it does |
|---|---|---|
| `modules` | `["loadout"]` | the modules a session installs besides the core and cloud; loadout is always added |
| `extras` | `{}` | per module, the extras a session installs with it |
| `install_from` | empty | where a session installs Moxi from: empty for the package index, which holds only released modules, or `git+https://github.com/<owner>/<repo>@<ref>` |
| `environment` | empty | the cloud environment the session link names |
| `loadout_repo` | empty | the GitHub repo, `owner/name`, that holds your loadout folder |
| `env` | `{ CLAUDE_CODE_PROMPT_CACHE_TTL = "1h" }` | the lines `moxi cloud script --env` prints; anyone who uses the environment can read them, so no secrets |
| `cli_wait_s` | `120` | how long, in seconds, `start --cli` lets `claude --cloud` run on a private terminal |

The `env` default asks Claude Code for the 1-hour prompt cache, which needs Claude Code
2.1.242 or later. A subscription within its included usage already gets the 1-hour cache.
With an API key or usage credits, a 1-hour cache write bills at a higher rate than the
5-minute one; set `env` to `{}` to leave it out.

Per project, the `repos` table holds what no other module knows, one row per project
repo:

```sh
moxi config set cloud repos.acme/api '{ memory_repo = "acme/api-memory" }'
```

A row may set `memory_repo` (the repo memory exports this project to), `environment`
and `loadout_repo` (each in place of the module key for this project).

## Notes

A cloud session gets no notes yet. cloud attaches a project's notes only through a
per-project export from notes, which notes doesn't have yet; `start`, `setup` and the
doctor each say so.

## Doctor

`moxi doctor cloud` checks the settings and the `repos` rows, the loadout folder's
remote, loadout's push (a warning when it is off, naming the install line that turns it
on), the notes line, each `memory_repo`'s export folder, what `start --cli` needs here
(`claude` on `PATH` and signed in, and a private terminal), and `install_from`.
