"""The flag catalogs: what a launch may set, and how each harness command spells it.

One TOML file per harness ships in the package, `catalog/claude.toml` and
`catalog/codex.toml`, and a third, `catalog/launcher.toml`, holds the launcher's own rows,
which no harness spells (`harness`, `cwd`, `brief`, `target` and the rest). Each row is a
table keyed by the launcher's name for it. Its fields are `moxi.config.Key`'s shape plus
the catalog's own:

    type, default, doc, values, env, retired
             as a config key. A default of "" (or [] or false) means the row is not set.
             On a `string` row `values` lists suggestions, and any string is taken; on an
             `enum` it is the set of values the row takes. `env` names a variable spelled
             with the launcher's prefix. A retired row takes no other field: it says
             what to do instead, and setting it is refused, code `retired`.
    flag     the harness spelling (`--model`, `-m`); a launcher row has none
    aliases  other spellings of the same flag that the harness's `--help` lists
             (`--allowed-tools` beside `--allowedTools`)
    repeatable, variadic
             on a `list` row: the flag may appear once per item; the flag takes several
             values. Either way each item is composed as `<flag> <item>`.
    optional_value
             the flag takes an optional value: the row is false (absent), true (the bare
             flag) or a value, which is composed as `<flag>=<value>`, so no bare token
             ever follows the flag
    modes    the commands the row composes into, with the spelling each one takes. A
             list of mode names means each takes `flag`. A table maps a mode to its
             spelling: a flag, or a table with `flag`, an optional `value` template and
             an optional `join`. A template holds `{value}` (the value as text), `{toml}`
             (the value as a TOML literal, a list whole) or `{cwd_toml}` (the launch's
             directory as a TOML string); a `join` puts a list's items in one token.
    items    on a `list` row: "path" when each item is a path, or "setting" when each
             item is a `<key>=<value>` setting (`parse_setting`: a TOML dotted key,
             where a quoted part stays one part, and a value read as a TOML value,
             else as the bare string)
    config_path
             on a harness row with a composer of its own: the dotted path the row sets
             in the one object its composer builds, its parts names or `<agent>` (the
             `agent` row's value) or `<item>` (one item of the row's list). Only that
             composer reads it; a plain harness's file takes none
    owned    the launcher sets the row itself; it is never offered, and a pass-through
             flag that spells it is refused
    posture  the row is part of the permission posture
    since    the harness version that added the flag; an older harness is not expected
             to list it
    hidden   the harness's `--help` does not list the flag
    look_up  the command that lists the values this computer has for the row, which
             `moxi launcher catalog` prints as `values here: COMMAND`
    requires a Moxi module that must be installed for the row to be offered, or a list
             of them, all needed
    condition
             a condition on this system or the launch's harness that must hold for the
             row to be offered, by name (`CONDITIONS`): `cache-timer`, cache's timer
             asks about the harness's sessions;
             `profile-dir`, the selected harness publishes a profile variable;
             `memory-snapshot`, memory publishes its memory snapshot seat (interface
             5); `slots-here`, slots run here; `usage-state-home`, usage publishes its
             state-home variable
    retired_values
             on an `enum` row: a table from each value the row no longer takes to what
             to do instead. Setting one is refused, code `retired`, before the row's
             `values` are tested; a replay reads it as the row's unset value.
    when     on an `enum` row: per value, what that value needs besides the row's own:
             `requires` (modules), `condition`, `target` (the launch's target), and
             `refused` and `hint`, the words a launch or preset that breaks it is refused
             with
    offered_with
             another launcher row: this row is offered only when that one is set off its
             default
    fork     what a fork of a session (`moxi launcher fork`) does with the row, which
             every row names, so a row added later is classed before it ships: `copy`,
             the value as the parent ran it, for a row that shapes the request the
             harness sends; `drop`, the row unset, for a row about who the session is,
             what its first turn says, or how it lives and ends; `own`, the row composed
             again for the fork, for a row the launcher composes for each launch itself
    unset    the value that sets nothing and composes no flag: on an `int` or `float`
             row, the number its harness reads as no value; on a `bool` row, `true`, so
             the row's flag (one that turns a thing off) is composed when the value is
             false

The modes are Claude's `interactive` (`claude`) and `print` (`claude -p`), and Codex's
`interactive` (`codex`), `exec` (`codex exec`) and `host` (turns' Codex host, and comms'
Codex wrapper, which takes the host's flags). A harness file also holds one `[catalog]`
table: the harness, the version its lists were checked against, and per `--help` command
(`[catalog.help.<name>]`) the argv that prints it, the modes it covers and the flags it
lists that no row spells (`others`). Its `[catalog.modes.<mode>]` tables name the
harness's modes, in order, each with `words`, how a refusal names its command; `MODES`
and `COMMANDS` are read from them. Its other fields, each optional:

    composer     "plain" for the general composer (`compose/plain.py`), which composes
                 the harness from this file alone; absent for a harness with its own
    command      the program a plain launch runs, required with `composer = "plain"`
    links        the Moxi modules the harness's launches use; a launch of it composes as
                 if no other were installed, so a launcher row that `requires` another is
                 not offered for it (`Row.unoffered`). Absent: every module. A plain
                 harness's mode table may name its own, which replace these for the
                 targets that mode takes (`linked`)
    passthrough  whether flags the catalog doesn't know pass on (default true). With
                 false any flag passed on is refused (`NoPassthrough`), and
                 `[defaults] extra_flags` is left out of the harness's launches
    env_remove   environment names taken out of the child's environment, after the scrub
    trust_env    a plain harness's table of environment names and values that trust a
                 folder for one launch, outside ACP (Grok's `GROK_FOLDER_TRUST = "0"`).
                 Where the launch leaves trust to the harness, it removes these names
                 from the caller's environment
    search       `[catalog.search]`: per system (`linux`, `macos`, `windows`), the folders
                 the harness's own installers use, tried in order after `PATH` for a
                 launch or a sign-in read asked from another machine (`targets.locate`)
    background_stop_line
                 a regular expression for the line the harness writes to its run log when
                 it stops background work still running at its run's end; left out where
                 it writes none (`tick.background_stopped`)
    signin       `[catalog.signin]`: how its sign-in is read (`signin`): `status`, the
                 status command's arguments after the found command; `login`, what the
                 user runs to sign in; `env`, the harness's own sign-in names in the
                 environment; `model_flag`, the flag the status command takes the
                 launch's model with; and `[catalog.signin.keychain]`, per system, the
                 name of the keychain item that holds the sign-in there
    traits       `[catalog.traits]`: what the launcher does with the harness's launched
                 session, its comms name and its first turn's command line (`TRAITS`,
                 `traits`). Each key takes one of its values, and an absent key, or an
                 absent table, takes the first, which is a plain harness's answer. A plain
                 harness's file takes no table: the launcher reaches nothing of its
                 sessions. The keys:
                   agents        whether a directed wait reads the session's agents list
                                 as well as its open turn
                   batch_prompt  whether its first turn may ride the command line of a
                                 command found as a Windows batch file: npm's
                                 cmd-shim is then run as what the shim runs
                                 (`targets.runnable`), and another batch file is
                                 refused
                   cache         whether the launcher reads its prompt cache and its
                                 transcript
                   fork          whether the launcher forks its sessions
                   identity      whether its launches carry a comms name: `none`; `own`,
                                 bound in the harness's own session; `wrapper`, bound
                                 through comms' wrapper for it
                   resume        whether the launcher resumes its sessions, and park parks
                                 its slots
                   turns         whether turns reads the launched session, and how it is
                                 found: `none`; `session-id`, by the session id the
                                 launcher mints; `host`, by the pid of turns' host process
                                 for the harness
    trust        `[catalog.trust]`: how a plain harness settles a slot launch's folder
                 trust: `flag`, the session-only settings flag; `key`, the saved settings
                 list holding trusted folders; `saved`, the saved settings file read but
                 never written; optional `git`, read rules for a linked worktree's git
                 folders; and optional `quiet`, session-only values for unattended slots

A plain harness's mode tables also take `args` (the words after the command), `targets`
(the launch targets that compose in the mode, each in one mode), `target_values` (row
values the mode always sets for one target), `links` (the Moxi modules a launch on one
of the mode's targets uses, in place of the file's `links`: a list of distinct module
names, at least one), `prompt` (where the first turn goes: `argv`,
the first word after `args`; `flag`, the word after `prompt_flag`; `file`, a run file
whose path follows `prompt_flag`; absent, the mode takes none), `prompt_flag` and
`compaction_off`: what a launch in the mode adds while the launcher's
`compaction.enabled` is off, `args` (words after the rows) and `env` (names set in the
child's environment), when the harness has a per-run control for its automatic
compaction. A mode without one launches with a warning instead. A harness with its own
composer takes `compaction_off` too, beside `words`, and its composer reads it.

What this module gives the rest of the launcher:

- `load(harness)` and `launcher()`: the parsed catalogs, checked when read; `offered(...)`
  the rows a user may set on this install, for a harness when one is named, and on a
  launch target when one is; `offered_somewhere(...)` the rows some launch target of a
  harness takes (`launch_targets`); `plain`, `linked` (what a launch of a harness on a
  target uses) and `passes_on`, what a harness's `[catalog]` table says of its launches;
  `traits`, what the launcher does with a harness's launched session, and
  `not_reached(harness, act)`, the refusal of an act a trait doesn't allow.
- `forked(harness, values)`: a fork's values from its parent's, by each row's `fork`
  class.
- `refuse_values(harness, values, chosen=...)`: the rules between a launch's values that
  `when` and `offered_with` state, each refused with its own words, and the rules no row
  states: a scratch launch can't recycle itself (`refuse_scratch_recycle`), a set
  `warn_at` is `off` or a warning mark (`refuse_warn_mark`), a `stop_at` is a multiple
  `<k>x` past a `warn_at` multiple (`refuse_stop_mark`), a `hand_in_root` names an
  existing folder (`refuse_hand_in_root`), and `start_text_off` leaves the launcher's own
  start text alone (`start_text.refuse`).
- `Row.check(value)` and `Row.tokens(mode, value, cwd=...)`: a value checked against its
  row, and the tokens one mode spells it as.
- `fit(harness, mode, values, chosen)`: the modes rule. A composed command carries only
  flags its own command accepts: a row whose `modes` lacks the launch's mode is left out
  when its value is a default, and the launch is refused naming the row and the mode when
  its value was chosen for this launch.
- `build_parser` and `parse`: the parser of a launch's flags, generated from the launcher's
  rows and the chosen harness's, read with `parse_known_args`. An unknown flag passes on
  with one warning and goes last; a pass-through flag that spells an owned or a posture
  row is refused naming the row.
- `diff(harness)`: each `--help` the harness's modes compose for, compared with the
  catalog. It is the one place the launcher reads human-readable output, and it is the
  harness's, not a Moxi module's.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import tomllib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cache
from pathlib import Path
from types import MappingProxyType

from moxi import exit as codes
from moxi import names
from moxi.config import Key

MODULE = "launcher"
#: The harnesses a catalog ships for. Each has its file, `catalog/<harness>.toml`.
HARNESSES = (
    "antigravity",
    "claude",
    "codex",
    "copilot",
    "grok",
    "muse",
    "opencode",
    "pi",
)


class _FromFiles(Mapping):
    """A table read from the shipped catalogs' `[catalog.modes.*]` tables on first use:
    the modes of each harness (`MODES`), or how a refusal names each mode's command
    (`COMMANDS`)."""

    def __init__(self, part: int):
        self._part = part

    def _table(self) -> Mapping:
        return _shipped_modes()[self._part]

    def __getitem__(self, key):
        return self._table()[key]

    def __iter__(self):
        return iter(self._table())

    def __len__(self) -> int:
        return len(self._table())

    def __repr__(self) -> str:
        return repr(dict(self._table()))


#: The modes each harness's commands compose in, in its file's order.
MODES: Mapping[str, tuple[str, ...]] = _FromFiles(0)
#: How a refusal names a mode's command, by (harness, mode): the mode table's `words`.
COMMANDS: Mapping[tuple[str, str], str] = _FromFiles(1)
#: The name of the launcher's own rows, in place of a harness.
LAUNCHER = "launcher"
#: The launcher row that holds the flags passed on to the harness, last on its argv.
#: The parser fills it from unknown flags and the words after `--`.
EXTRA = "extra_flags"
#: The launcher row whose `false` opts a seat out of comms' policy directors.
TAKES_POLICY = "takes_policy_directors"
#: The launcher row that says who may steer a session in the middle of its turn.
STEERED_BY = "steered_by"
#: The launcher row that gives a session comms' message tools where its shell can send.
COMMS_TOOLS = "comms_tools"
#: Flags with no row of their own that set what a posture row sets, per harness: the
#: posture row each one stands in for. Passed on, each would change the posture without
#: the posture check, so each is refused like that row, in every mode. Claude's two skip
#: or offer to skip every permission check; Codex's bypass drops the sandbox and the
#: approvals, its approve-for-me hands approvals to an automatic reviewer, and its host
#: takes a permissions profile in place of a sandbox mode. Codex also takes hidden
#: aliases that its `--help` never shows, so the help check can't find them: `--yolo`
#: for the bypass and `--not-so-yolo` for approve-for-me. Grok's approve every tool
#: (`--always-approve`, and its hidden `--yolo`) or add an allow rule (`--allow`, and the
#: hidden `--allowedTools` and `--allowed-tools`), each what its permission mode sets.
#: Muse's `--yolo` turns approval and the sandbox off and trusts the folder; it stands
#: in for `disable_approval`. OpenCode reads its hidden `--yolo` and
#: `--dangerously-skip-permissions` as `--auto`, which `auto_approve` spells.
POSTURE_FLAGS = {
    "claude": {"--dangerously-skip-permissions": "permission_mode",
               "--allow-dangerously-skip-permissions": "permission_mode"},
    "codex": {"--permissions": "sandbox",
              "--dangerously-bypass-approvals-and-sandbox": "sandbox",
              "--yolo": "sandbox",
              "--approve-for-me": "approval",
              "--not-so-yolo": "approval"},
    "grok": {"--always-approve": "permission_mode",
             "--yolo": "permission_mode",
             "--allow": "permission_mode",
             "--allowedTools": "permission_mode",
             "--allowed-tools": "permission_mode"},
    "muse": {"--yolo": "disable_approval"},
    "opencode": {"--dangerously-skip-permissions": "auto_approve",
                 "--yolo": "auto_approve"},
}
#: Passed-on flags the launcher cannot judge: what one does depends on content supplied
#: with it, on what the person's own configuration holds, or on something its help speaks
#: of and nobody has tried. Such a flag passes only where the launch allows words the
#: launcher cannot judge, and each one it lets through is named with that reason.
UNJUDGED_FLAGS = {
    "claude": {
        "--agents", "--plugin-url", "--print", "--restricted", "--safe-mode",
        "--setting-sources", "-p",
    },
    "codex": {
        "--dangerously-bypass-hook-trust", "--disable", "--enable", "--ignore-rules",
        "--ignore-user-config", "--trust",
    },
    "grok": {
        "--agents", "--tools",
    },
    "muse": {
        "--agents", "--enable-shell-tool",
    },
}
#: Flags a launch never passes on, though the harness's command takes them, per harness,
#: each with what to do instead; `HELD_OWNERS` names whose flags they are. Of turns'
#: Codex host: a thread is resumed only through the launcher's own resume, which adds
#: `--resume` itself, and forked only through its fork, which adds `--fork`; a launch
#: always runs the Codex window; an options file can set the sandbox where the posture
#: check can't see it; and the launcher gives the seat's instructions itself. Of
#: OpenCode: `--pure` loads no plugin, so turns' guards would not run; where a server
#: listens and who may reach it are turns' host's; a session is resumed and forked only
#: through the launcher's resume and fork; and the launch's directory is the launcher's.
#: Of Pi: a session is resumed, forked and kept only through the launcher; turns'
#: extension must load; the agent folder is the environment's `PI_CODING_AGENT_DIR`;
#: the output mode is the composer's; and folder trust is settled by the launcher.
HELD_FLAGS = {
    "codex": {
        "--resume": "resume a past session with moxi launcher resume",
        "--fork": "fork a session with moxi launcher fork",
        "--no-window": "a launch always runs the Codex window; leave --no-window out",
        "--options-file": "an options file can set the sandbox where the posture check "
                          "can't see it; give each setting with its own option, or with "
                          "--config",
        "--instructions-file": "give the seat's instructions with the launcher's own "
                               "--instructions-file, before any --",
    },
    "opencode": {
        "--attach": "a launch starts its own OpenCode; leave --attach out",
        "--continue": "resume a past session with moxi launcher resume",
        "--cors": "who may reach OpenCode's server is turns' host's; leave --cors out",
        "--fork": "fork a session with moxi launcher fork",
        "--hostname": "where OpenCode's server listens is turns' host's; leave --hostname "
                      "out",
        "--mdns": "where OpenCode's server listens is turns' host's; leave --mdns out",
        "--mdns-domain": "where OpenCode's server listens is turns' host's; leave "
                         "--mdns-domain out",
        "--password": "who may reach OpenCode's server is turns' host's; leave --password "
                      "out",
        "--port": "where OpenCode's server listens is turns' host's; leave --port out",
        "--pure": "it loads no plugin, so turns' guards would not run; leave --pure out",
        "--session": "resume a past session with moxi launcher resume",
        "--username": "who may reach OpenCode's server is turns' host's; leave --username "
                      "out",
        "-c": "resume a past session with moxi launcher resume",
        "-p": "who may reach OpenCode's server is turns' host's; leave -p out",
        "-s": "resume a past session with moxi launcher resume",
        "-u": "who may reach OpenCode's server is turns' host's; leave -u out",
    },
    "pi": {
        "--agent-dir": "Pi's agent folder is the environment's PI_CODING_AGENT_DIR; set "
                       "that in place of --agent-dir",
        "--approve": "the launcher settles the folder's trust; leave --approve out",
        "--continue": "resume a past session with moxi launcher resume",
        "--export": "a launch runs a session; export one with pi --export outside a launch",
        "--fork": "fork a session with moxi launcher fork",
        "--mode": "the launch's output mode is the launcher's; leave --mode out",
        "--no-approve": "the launcher settles the folder's trust; leave --no-approve out",
        "--no-extensions": "turns' extension must load; leave --no-extensions out",
        "--no-session": "a launch keeps its session, which resume and fork read; leave "
                        "--no-session out",
        "--resume": "resume a past session with moxi launcher resume",
        "--session": "resume a past session with moxi launcher resume",
        "-a": "the launcher settles the folder's trust; leave -a out",
        "-c": "resume a past session with moxi launcher resume",
        "-na": "the launcher settles the folder's trust; leave -na out",
        "-ne": "turns' extension must load; leave -ne out",
        "-r": "resume a past session with moxi launcher resume",
    },
}
#: Whose flags each harness's `HELD_FLAGS` are, as a refusal names them.
HELD_OWNERS = {"codex": "turns' Codex host", "opencode": "OpenCode", "pi": "Pi"}
#: OpenCode 1.19.5's yargs aliases across the root, TUI and `run` commands. Its parser
#: enables boolean negation, camel-case expansion, dot notation, short-option groups and
#: number parsing, and the command enables `populate--`; every other parser setting is
#: the yargs default. `_flag_keys` handles the four settings and aliases that can add or
#: change keys. `_first_word` handles option types, number parsing and `populate--`.
OPENCODE_YARGS_ALIASES = {
    "c": "continue",
    "f": "file",
    "h": "help",
    "i": "interactive",
    "m": "model",
    "p": "password",
    "s": "session",
    "u": "username",
    "v": "version",
}

#: How a flag with no catalog row takes values when it is passed on. Each entry was
#: read from the installed command's help and checked against its parser. An absent flag
#: stays unknown: the pass-through walk never guesses that it takes a value. Copilot and
#: Pi have no entries because neither command was installed for the check.
PASSTHROUGH_FLAG_CLASSES = {
    "claude": {
        "--agents": "one",
        "--allow-account-switch": "none",
        "--allow-dangerously-skip-permissions": "none",
        "--append-system-prompt": "one",
        "--autocompact": "one",
        "--ax-screen-reader": "none",
        "--background": "none",
        "--bare": "none",
        "--betas": "several",
        "--bg": "none",
        "--brief": "none",
        "--chrome": "none",
        "--cloud": "optional",
        "--continue": "none",
        "--dangerously-skip-permissions": "none",
        "--debug": "optional",
        "--debug-file": "one",
        "--desktop": "none",
        "--disable-slash-commands": "none",
        "--environment": "one",
        "--exclude-dynamic-system-prompt-sections": "none",
        "--fallback-model": "one",
        "--file": "several",
        "--fork-session": "none",
        "--forward-subagent-text": "none",
        "--from-pr": "optional",
        "--help": "none",
        "--ide": "none",
        "--include-hook-events": "none",
        "--include-partial-messages": "none",
        "--input-format": "one",
        "--json-schema": "one",
        "--no-chrome": "none",
        "--no-session-persistence": "none",
        "--output-format": "one",
        "--permission-prompts": "one",
        "--plugin-url": "one",
        "--print": "none",
        "--prompt-suggestions": "optional",
        "--remote-control-session-name-prefix": "one",
        "--replay-user-messages": "none",
        "--restricted": "none",
        "--safe-mode": "none",
        "--setting-sources": "one",
        "--system-prompt": "one",
        "--system-prompt-snapshot": "one",
        "--teleport": "optional",
        "--tmux": "none",
        "--verbose": "none",
        "--version": "none",
        "--worktree": "optional",
        "-c": "none",
        "-d": "optional",
        "-h": "none",
        "-p": "none",
        "-v": "none",
        "-w": "optional",
    },
    "codex": {
        "--approve-for-me": "none",
        "--color": "one",
        "--dangerously-bypass-approvals-and-sandbox": "none",
        "--dangerously-bypass-hook-trust": "none",
        "--disable": "one",
        "--enable": "one",
        "--ephemeral": "none",
        "--help": "none",
        "--ignore-rules": "none",
        "--ignore-user-config": "none",
        "--image": "several",
        "--json": "none",
        "--local-provider": "one",
        "--no-alt-screen": "none",
        "--oss": "none",
        "--output-last-message": "one",
        "--output-schema": "one",
        "--remote": "one",
        "--remote-auth-token-env": "one",
        "--search": "none",
        "--strict-config": "none",
        "--thread-source": "one",
        "--trust": "none",
        "--version": "none",
        "-V": "none",
        "-h": "none",
        "-i": "several",
        "-o": "one",
    },
    "copilot": {},
    "grok": {
        "--agent": "one",
        "--agents": "one",
        "--allow": "one",
        "--allowed-tools": "one",
        "--allowedTools": "one",
        "--always-approve": "none",
        "--continue": "none",
        "--debug": "none",
        "--debug-file": "one",
        "--deny": "one",
        "--disable-web-search": "none",
        "--disallowedTools": "one",
        "--fork-session": "none",
        "--fullscreen": "none",
        "--help": "none",
        "--include-partial-messages": "none",
        "--json-schema": "one",
        "--leader-socket": "one",
        "--memory-flush": "none",
        "--no-alt-screen": "none",
        "--no-plan": "none",
        "--oauth": "none",
        "--prompt-file": "prompt",
        "--prompt-json": "prompt",
        "--ref": "one",
        "--restore-code": "none",
        "--resume": "optional",
        "--rules": "one",
        "--session-id": "one",
        "--single": "prompt",
        "--system-prompt": "one",
        "--system-prompt-file": "one",
        "--system-prompt-override": "one",
        "--tools": "one",
        "--verbatim": "none",
        "--version": "none",
        "--worktree": "optional",
        "--worktree-ref": "one",
        "--yolo": "none",
        "-c": "none",
        "-h": "none",
        "-p": "prompt",
        "-r": "optional",
        "-s": "one",
        "-v": "none",
        "-w": "optional",
    },
    "muse": {
        "--agents": "one",
        "--allow-workspace-switch": "none",
        "--api-key-stdin": "none",
        "--base-url": "one",
        "--context-compaction-hard-threshold": "one",
        "--context-compaction-soft-threshold": "one",
        "--context-compaction-strategy": "one",
        "--contributor-mode": "one",
        "--disable-reminders": "none",
        "--disable-shell": "none",
        "--disable-web-tools": "none",
        "--disable-write": "none",
        "--echo-delay-ms": "one",
        "--enable-shell-tool": "none",
        "--help": "none",
        "--image": "one",
        "--list-models": "none",
        "--max-tool-output-bytes": "one",
        "--no-foreign-personal-context": "none",
        "--no-parallel-tool-calls": "none",
        "--no-session-log": "none",
        "--output-schema": "one",
        "--parallel-tool-calls": "none",
        "--preset": "one",
        "--prompt-file": "prompt",
        "--provider": "one",
        "--session-id": "one",
        "--subagent-worktree-isolation": "none",
        "--user-input-auto-resolve": "none",
        "--version": "none",
        "--workspace": "one",
        "--worktree": "optional",
        "--worktree-base": "one",
        "--worktree-existing": "one",
        "--yolo": "none",
        "-V": "none",
        "-h": "none",
        "-w": "optional",
    },
    "opencode": {
        "--attach": "one",
        "--command": "prompt",
        "--continue": "none",
        "--cors": "several",
        "--dangerously-skip-permissions": "none",
        "--dir": "one",
        "--file": "several",
        "--fork": "none",
        "--help": "none",
        "--hostname": "one",
        "--interactive": "none",
        "--log-level": "one",
        "--mdns": "none",
        "--mdns-domain": "one",
        "--mini": "none",
        "--no-replay": "none",
        "--password": "one",
        "--port": "one",
        "--print-logs": "none",
        "--prompt": "prompt",
        "--pure": "none",
        "--replay-limit": "one",
        "--session": "one",
        "--thinking": "none",
        "--username": "one",
        "--version": "none",
        "--yolo": "none",
        "-c": "none",
        "-f": "several",
        "-h": "none",
        "-i": "none",
        "-p": "one",
        "-s": "one",
        "-u": "one",
        "-v": "none",
    },
    "pi": {},
}

#: Why each flag of `PASSTHROUGH_FLAG_CLASSES` passes on, per harness, by one of three
#: reasons. `tried`: the installed harness was run with it against a scripted model, and
#: a call it asks about was still asked about. `narrows`: its help says that it only
#: denies, narrows, names or logs something. `silent`: its help says nothing of asking.
#: A flag of the table in none of them, in no row and in no table of refused flags is one
#: the launcher cannot judge (`_unreasoned`).
PASSTHROUGH_REASONS = {
    "claude": {
        "tried": frozenset({
            "--bare", "--permission-prompts",
        }),
        "narrows": frozenset({
            "--background", "--bg", "--brief", "--debug", "--forward-subagent-text",
            "--include-hook-events", "--verbose", "-d",
        }),
        "silent": frozenset({
            "--allow-account-switch", "--append-system-prompt", "--autocompact",
            "--ax-screen-reader", "--betas", "--chrome", "--cloud", "--continue",
            "--debug-file", "--desktop", "--disable-slash-commands", "--environment",
            "--exclude-dynamic-system-prompt-sections", "--fallback-model", "--file",
            "--fork-session", "--from-pr", "--help", "--ide",
            "--include-partial-messages", "--input-format", "--json-schema",
            "--no-chrome", "--no-session-persistence", "--output-format",
            "--prompt-suggestions", "--remote-control-session-name-prefix",
            "--replay-user-messages", "--system-prompt", "--system-prompt-snapshot",
            "--teleport", "--tmux", "--version", "--worktree", "-c", "-h", "-v", "-w",
        }),
    },
    "codex": {
        "tried": frozenset({
            "--search",
        }),
        "narrows": frozenset({
            "--color", "--local-provider", "--output-last-message", "--strict-config",
            "-o",
        }),
        "silent": frozenset({
            "--ephemeral", "--help", "--image", "--json", "--no-alt-screen", "--oss",
            "--output-schema", "--remote", "--remote-auth-token-env", "--thread-source",
            "--version", "-V", "-h", "-i",
        }),
    },
    "grok": {
        "tried": frozenset({
            "--agent", "--rules", "--system-prompt", "--system-prompt-file",
            "--system-prompt-override",
        }),
        "narrows": frozenset({
            "--deny", "--disable-web-search", "--disallowedTools",
        }),
        "silent": frozenset({
            "--continue", "--debug", "--debug-file", "--fork-session", "--fullscreen",
            "--help", "--include-partial-messages", "--json-schema", "--leader-socket",
            "--memory-flush", "--no-alt-screen", "--no-plan", "--oauth", "--ref",
            "--restore-code", "--resume", "--session-id", "--verbatim", "--version",
            "--worktree", "--worktree-ref", "-c", "-h", "-r", "-s", "-v", "-w",
        }),
    },
    "muse": {
        "tried": frozenset({
            "--user-input-auto-resolve", "--workspace",
        }),
        "narrows": frozenset({
            "--disable-reminders", "--disable-shell", "--disable-web-tools",
            "--disable-write", "--max-tool-output-bytes",
            "--no-foreign-personal-context", "--no-parallel-tool-calls",
            "--parallel-tool-calls", "--subagent-worktree-isolation",
        }),
        "silent": frozenset({
            "--allow-workspace-switch", "--api-key-stdin", "--base-url",
            "--context-compaction-hard-threshold",
            "--context-compaction-soft-threshold", "--context-compaction-strategy",
            "--contributor-mode", "--echo-delay-ms", "--help", "--image",
            "--list-models", "--no-session-log", "--output-schema", "--preset",
            "--provider", "--session-id", "--version", "--worktree", "--worktree-base",
            "--worktree-existing", "-V", "-h", "-w",
        }),
    },
    "opencode": {
        "tried": frozenset(),
        "narrows": frozenset(),
        "silent": frozenset({
            "--file", "--help", "--interactive", "--log-level", "--mini", "--no-replay",
            "--print-logs", "--replay-limit", "--thinking", "--version", "-f", "-h",
            "-i", "-v",
        }),
    },
}


@dataclass(frozen=True)
class PassthroughIssue:
    """One span the pass-through walk cannot hand to a harness: `prompt` when the
    harness reads it as the first turn, `unclear` when its place cannot be known, or
    `separator` for a second `--`. `start` and `stop` index the original words."""

    start: int
    stop: int
    reason: str
    word: str
    flag: str | None = None


@dataclass(frozen=True)
class Positionals:
    """What a mode's command reads its first word that is no flag and no flag's value
    as: a subcommand when the word names one, else the project folder it starts in.
    `switches` are the exact flags yargs knows are boolean: the word after any other flag
    is that flag's value, as is `true` or `false` after a switch, and a `--no-` flag takes
    none. The command reads no word after a `--`.
    `commands` are the subcommands a launch passes on; `held` the ones it never passes
    on, each with what to do instead; `project` what to do instead of any other word."""

    switches: frozenset[str]
    commands: frozenset[str]
    held: Mapping[str, str]
    project: str


#: The first word a mode's command reads as a subcommand or its project folder, per
#: harness and mode (`Positionals`). OpenCode's TUI (`opencode [project]`) does: a word
#: passed on would start it in another folder, start OpenCode's server or attach to one,
#: which its `HELD_FLAGS` --dir, --port and --attach are held for. Its `run` reads every
#: such word as the message's.
HELD_POSITIONALS = {
    "opencode": {
        "interactive": Positionals(
            switches=frozenset({
                "--auto", "--continue", "--dangerously-skip-permissions",
                "--dangerouslySkipPermissions", "--demo", "--fork", "--help", "--mdns",
                "--mini", "--no-replay", "--noReplay", "--print-logs", "--printLogs",
                "--pure", "--replay", "--version", "--yolo", "-c", "-h", "-v",
            }),
            commands=frozenset({
                "acp", "agent", "auth", "completion", "db", "debug", "export", "github",
                "import", "mcp", "models", "plug", "plugin", "pr", "providers",
                "session", "stats", "uninstall", "upgrade",
            }),
            held={
                "attach": "a launch starts its own OpenCode; leave attach out",
                "run": "a launch chooses OpenCode's command from its target; leave run out",
                "serve": "where OpenCode's server listens is turns' host's; leave serve "
                         "out",
                "web": "where OpenCode's server listens is turns' host's; leave web out",
            },
            project="the launch's directory is the launcher's; launch with --cwd",
        ),
    },
}
#: Values of a flag a launch never passes on, per harness, though the harness takes the
#: flag with other values, compared case-blind. Muse's contributor mode is the person's
#: own choice, so Moxi never turns it off.
HELD_VALUES = {"muse": {"--contributor-mode": ("off",)}}
#: Config overrides a launch never passes on, per harness: the flags that carry a
#: `key=value` override, and the keys held, each a whole key or, ending in `*`, a prefix
#: (`key_matches`). Muse documents no key for its contributor mode, so every key that
#: starts with `contributor` is held.
HELD_KEYS = {"muse": (("-c", "--config"), ("contributor*",))}
#: Why a held value or key is refused, and what to do instead, per harness.
HELD_WORDS = {"muse": ("contributor mode stays as you set it in Muse; Moxi never passes "
                        "contributor mode off", "to set it on, pass --contributor-mode on")}
#: What to do instead, for an owned row whose plain "leave it out" would leave the user
#: stuck: (harness, row) to the hint. `codex exec` runs outside a git repository only
#: with its git check skipped, which the launcher does for a scratch launch alone (a
#: trusted directory doesn't pass that check).
OWNED_HINTS = {
    ("codex", "skip_git_check"): "leave it out; a headless Codex launch runs outside a git "
                                 "repository only with --scratch, so launch with --scratch "
                                 "or in a git repository",
}
#: Config overrides that set what a posture row sets, per harness: the flags that carry a
#: `key=value` override (in any mode), and each key with the posture row it stands in for.
#: An override with one of these keys, passed on or as a `config` item, is refused like
#: the row, in every mode. A key ending in `*` is a prefix, compared case-blind: Muse
#: documents its permission profiles under `permissions.` and no key for its approval
#: mode or sandbox, so every key that starts like those flags is fenced. A key ending in
#: `.*` is also the bare table name (`permissions`), since Muse reads a bare
#: `permissions={...}` as its whole permissions table.
POSTURE_KEYS = {
    "claude": ((), {}),
    "codex": (("-c", "--config", "--option"),
              {"sandbox_mode": "sandbox", "approval_policy": "approval"}),
    "muse": (("-c", "--config"), {"permissions.*": "permission_profile",
                                     "approval*": "approval_mode",
                                     "sandbox*": "disable_sandbox"}),
    "opencode": ((), {"permission": "permission", "tools": "permission",
                      "permission.*": "permission", "tools.*": "permission",
                      "agent.*.permission": "permission",
                      "agent.*.tools": "permission"}),
}
#: The config-object paths a flag row sets besides its flag, per harness, each path
#: with the row that sets it: a `config` item at one of these paths is refused naming
#: that row (`refuse_config_keys`). OpenCode's `model` row also sets each agent's
#: model, and its `agent` row sets the object's `default_agent`.
CONFIG_ROW_PATHS = {
    "opencode": {"model": (("model",), ("agent", "*", "model")),
                 "agent": (("default_agent",),)},
}
#: The config-object keys an owner sets, per harness, each with the owner's words:
#: a `config` item at one is refused naming the owner. OpenCode's are its compaction
#: setting (the launcher's one setting, never a per-launch key), turns' plugin load
#: and turns' host's server.
CONFIG_OWNED_KEYS = {
    "opencode": {"compaction": "the launcher's compaction setting",
                 "plugin": "turns' plugin load",
                 "server": "turns' host's server"},
}
#: Claude's `--settings` (a file or a JSON string) takes a `permissions` table whose
#: entries set what these posture rows set. Settings holding one are refused like the
#: row, in a text as in a file (`read_settings`).
SETTINGS_FLAG = "--settings"
POSTURE_SETTINGS = {"claude": {"defaultMode": "permission_mode", "allow": "allowed_tools",
                               "deny": "disallowed_tools"}}
#: Settings keys the launcher knows and knows nothing in that turns asking off, judged
#: key by key wherever settings are given, as a text or in a file. A key in neither
#: this set nor `SETTINGS_UNJUDGED` is one the launcher cannot judge either, so a
#: newer key is treated the same way until the table knows it.
SETTINGS_KNOWN = frozenset({
    "alwaysThinkingEnabled", "apiKeyHelper", "cleanupPeriodDays", "editorMode",
    "env", "includeCoAuthoredBy", "language", "model", "outputStyle",
    "respectGitignore", "theme", "verbose",
})
#: Settings keys whose value is supplied content of its own, so what it does depends
#: on that content and the launcher cannot judge it from the key alone.
SETTINGS_UNJUDGED = frozenset({"hooks", "sandbox"})
#: Keys under a settings `permissions` table the launcher knows and knows nothing in
#: that turns asking off.
SETTINGS_PERMISSIONS_KNOWN = frozenset({"additionalDirectories"})
#: Settings keys the launch takes, as `SETTINGS_KNOWN` says, that still ask less in a
#: preset's settings: a command Claude Code runs for its key, the environment the
#: session and its commands get, and folders added to its reach.
SETTINGS_ASKING_LESS = frozenset({
    "apiKeyHelper",
    "env",
    "permissions.additionalDirectories",
})
#: The restrictions a settings value holds that other settings in its place lose: each
#: rule of these `permissions` lists, and these keys' values.
SETTINGS_RESTRICTING_RULES = ("ask", "deny")
SETTINGS_RESTRICTING_KEYS = ("permissions.defaultMode", "sandbox")

#: The marks of a row's `asks_less` that are no value of it. `*`: any value. The
#: relative ones are judged against the value the launch would take without the row's:
#: `<drops-defaults>`, a value that drops what your `[defaults]` set (a limit, or an
#: entry of a list that takes away); `<adds-to-defaults>`, an entry that a list your
#: `[defaults]` set leaves out. `<entries>`: each entry or key, judged by the row's own
#: function (`settings_asking_less`, `entries_asking_less`), which knows a short list
#: of harmless ones and marks every other. A list row's other marks are entries, one
#: ending in `*` every entry that starts with the rest, one starting with `*` every entry
#: that ends with the rest.
ANY_VALUE = "*"
DROPS_DEFAULTS = "<drops-defaults>"
ADDS_TO_DEFAULTS = "<adds-to-defaults>"
BY_ENTRY = "<entries>"
#: `<folder>`: a folder that isn't the one the launch takes without the row, where its
#: own files for the launch's tool allow something or nobody can tell. The caller says
#: which (`asks_less`' `start_dir_allows`); without its answer the folder counts.
START_DIR = "<folder>"
#: The rows `BY_ENTRY` judges, each with the harnesses whose row it judges (None: every
#: harness that has it).
BY_ENTRY_ROWS: Mapping[str, tuple[str, ...] | None] = MappingProxyType({
    "config": ("codex",),
    "extra_flags": None,
    "permission": ("opencode",),
    "settings": ("antigravity", "claude"),
})
#: The launcher rows `START_DIR` judges: each names the folder a launch starts in.
START_DIR_ROWS = (
    "cwd",
    "project",
)
#: Codex config keys that shape only what the model says and how it is shown, and
#: reach no permission, program, place or account: an override of one asks nothing
#: less. Every other key is marked.
CONFIG_HARMLESS = MappingProxyType({"codex": frozenset({
    "hide_agent_reasoning",
    "model_reasoning_effort",
    "model_reasoning_summary",
    "model_verbosity",
    "show_raw_agent_reasoning",
})})
#: Passed-on words that ask nothing less, per harness: flags that take no value and
#: change only what is shown. Every other word is marked, and a Codex config override
#: passed on is judged as a `config` entry.
PASSED_HARMLESS = MappingProxyType({"claude": frozenset({"--verbose"})})

TYPES = ("bool", "int", "float", "string", "enum", "path", "list")
KEY_FIELDS = ("type", "default", "doc", "values", "env", "retired")
OWN_FIELDS = ("flag", "aliases", "repeatable", "optional_value", "variadic", "modes",
              "items", "config_path", "owned", "posture", "since", "hidden", "requires",
              "condition", "when", "offered_with", "fork", "retired_values", "unset",
              "look_up")
#: What the browser's launch options read of a row: where it is drawn, what it is called,
#: which of its values can hurt and which ask less, and what it needs to be drawn or typed.
PANEL_FIELDS = ("group", "sub", "label", "danger", "asks_less", "carry", "shown_with",
                "typed_with")
FIELDS = KEY_FIELDS + OWN_FIELDS + PANEL_FIELDS
#: The groups a row is drawn in, in the order they are drawn. A `model` row is drawn with
#: the harness and the model, not among the options.
GROUPS = ("model", "access", "tools", "seat", "runs-in", "lifecycle", "config")
#: What a fork does with a row (the `fork` field): copy it, drop it, or compose it again.
FORK_CLASSES = ("copy", "drop", "own")
#: The fields of one value's table under `when`.
WHEN_FIELDS = ("requires", "condition", "target", "refused", "hint")
#: The harnesses whose sessions cache's timer asks about when cache does not say
#: (`cache_timed`): a cache that publishes no `TIMED_HARNESSES` keeps clock records for
#: Claude sessions only. A cache that also publishes `TIMED_HEADLESS_HARNESSES` times
#: those too, and a launcher offers their rows only where its composer refuses them on a
#: launch with a window.
CACHE_TIMED = ("claude",)
SPELLING_FIELDS = ("flag", "value", "join")
PLACEHOLDERS = ("{value}", "{toml}", "{cwd_toml}")
#: How long one `--help` (or `--version`) may run, in seconds.
HELP_TIMEOUT = 20.0

_FLAG = re.compile(r"--?[A-Za-z0-9][A-Za-z0-9-]*")
_NAME = re.compile(r"[a-z][a-z0-9_]*")
_VERSION = re.compile(r"\d+(?:\.\d+)+")
_PLACEHOLDER = re.compile(r"\{value\}|\{toml\}|\{cwd_toml\}")


# -- errors ---------------------------------------------------------------------------

class CatalogError(Exception):
    """A catalog file that does not hold to the format: the launcher's own bug."""

    def __init__(self, source: str, row: str | None, problem: str):
        self.source, self.row, self.problem = source, row, problem
        where = f"{source}: row {row!r}" if row else source
        super().__init__(f"{where}: {problem}")


class Refused(Exception):
    """A value or a flag a launch cannot take. `code` is the short code a refusal prints,
    `hint` what to do instead, `exit_code` what the command exits with."""

    code = "refused"
    exit_code = codes.REFUSED

    def __init__(self, row: str | None, problem: str, hint: str):
        self.row, self.problem, self.hint = row, problem, hint
        super().__init__(f"{problem}; {hint}")


class BadValue(Refused):
    """A value of the wrong type, or one an `enum` row does not take, or a flag the
    parser cannot read."""

    code = "bad-value"
    exit_code = codes.USAGE


class Retired(BadValue):
    """A retired row, or a value an `enum` row has retired (`retired_values`): the hint
    says what to do instead."""

    code = "retired"


class NotTaken(Refused):
    """A value chosen for this launch on a row the launch's mode does not compose."""

    code = "not-taken"

    def __init__(self, row: str, harness: str, mode: str):
        self.harness, self.mode = harness, mode
        command = COMMANDS[harness, mode]
        super().__init__(row, f"{row} is not taken by {command}",
                         f"leave {row} out of this launch, or launch another way")


class Owned(Refused):
    """A pass-through flag that spells a row the launcher sets itself, or a posture
    row, which is set through its own option so the posture check sees it. `mode`, when
    the launch's mode is known, keeps the hint from naming an option that mode does not
    take."""

    code = "owned"

    def __init__(self, row: "Row", token: str, mode: str | None = None):
        self.token = token
        if row.owned:
            problem = f"{token} sets {row.name}, which the launcher sets itself"
            hint = OWNED_HINTS.get((row.harness, row.name),
                                   f"leave {token} out of the flags passed on")
        else:
            problem = f"{token} sets {row.name}, a permission posture row"
            hint = _posture_hint(row.harness, row.name, token, mode)
        super().__init__(row.name, problem, hint)


class PostureFlag(Owned):
    """A pass-through flag with no row that sets what a posture row sets."""

    def __init__(self, row: str, token: str, harness: str | None = None,
                 mode: str | None = None):
        self.token = token
        Refused.__init__(self, row, f"{token} sets what the posture row {row} sets, and "
                                    "has no row of its own for the posture check to see",
                         _posture_hint(harness, row, token, mode))


class HeldFlag(Owned):
    """A flag of a harness's command that a launch never passes on (`HELD_FLAGS`), named
    as the harness's `HELD_OWNERS` entry names it."""

    def __init__(self, token: str, hint: str, harness: str = "codex"):
        self.token = token
        Refused.__init__(self, None, f"{token} is a flag of {HELD_OWNERS[harness]} that a "
                                     "launch does not pass on", hint)


class UnclassifiedFlag(Owned):
    """An OpenCode flag form whose yargs keys the launcher cannot classify safely."""

    def __init__(self, token: str):
        self.token = token
        Refused.__init__(self, None,
                         f"{token} uses an OpenCode flag form the launcher cannot classify",
                         "spell the option as a long flag or one short letter")


class UnjudgedFlag(Refused):
    """A passed-on word the launcher cannot judge from what it knows of it."""

    code = "passed-prompt"

    def __init__(self, token: str, source: str = "the API", *,
                 allow_off_posture: bool = True, unread: "Settings | None" = None):
        self.token = token
        if unread is not None:
            # `--off-posture` opens nothing here: the launch has no settings to write.
            Refused.__init__(self, EXTRA, f"{unread.problem} (from {source})",
                             unread_hint(unread.value))
            return
        hint = ("leave it out, or add --off-posture to pass a word Moxi does not know"
                if allow_off_posture else
                "leave it out of [defaults]; set it on the launches that need it instead")
        Refused.__init__(
            self, EXTRA,
            f"the word {_shown_passed_word(token)} from {source} is one Moxi "
            "does not know",
            hint)


class HeldPositional(Owned):
    """A word passed on that a mode's command would read as a subcommand a launch never
    passes on, or as the project folder it starts in (`HELD_POSITIONALS`)."""

    def __init__(self, token: str, harness: str, mode: str):
        self.token = token
        words = HELD_POSITIONALS[harness][mode]
        owner = HELD_OWNERS[harness]
        if token in words.held:
            problem = f"{token} is a command of {owner} that a launch does not pass on"
            hint = words.held[token]
        else:
            problem = (f"{token} would be the project folder {owner} starts in, which a "
                       "launch does not pass on")
            hint = words.project
        Refused.__init__(self, None, problem, hint)


def _shown_passed_word(word: str) -> str:
    """A passed word for a refusal: control characters removed and at most 80
    characters, quoted so an empty word is visible."""
    clean = "".join(char for char in word if char.isprintable())[:80]
    return repr(clean)


class PassedPrompt(Refused):
    """A passed word the harness reads as its prompt, or whose place is unclear."""

    code = "passed-prompt"

    def __init__(self, harness: str, issue: PassthroughIssue, source: str,
                 rewritten: str | None = None,
                 issues: Sequence[PassthroughIssue] = ()):
        self.harness = harness
        self.issue = issue
        self.issues = tuple(issues) or (issue,)
        self.source = source
        self.rewritten = rewritten
        shown = _shown_passed_word(issue.word)
        if len(self.issues) > 1:
            named = "; ".join(
                f"the word {_shown_passed_word(one.word)} from {source}"
                + (f" follows {one.flag}" if one.reason == "unclear" else "")
                for one in self.issues)
            problem = f"{named}: each would be a prompt to {harness} or cannot be placed"
            hint = ("move prompt text to the launch's brief, and write each other "
                    "value attached, as FLAG=VALUE")
            super().__init__(EXTRA, problem, hint)
            return
        if issue.reason == "unclear":
            problem = (f"the word {shown} from {source} follows {issue.flag}, and Moxi "
                       "does not know whether the harness reads it as that flag's value "
                       "or as a prompt")
            hint = (f"write the value attached, as {issue.flag}=VALUE, or move prompt "
                    "text to the launch's brief")
        elif issue.reason == "separator":
            problem = (f"the second -- from {source} and the words after it cannot be "
                       f"passed to {harness}")
            hint = "leave the second -- out, and move prompt text to the launch's brief"
        else:
            problem = f"the word {shown} from {source} would be a prompt to {harness}"
            if rewritten is not None:
                hint = f"run this command instead:\n{rewritten}"
            elif source == "the page":
                hint = "move the text from Extra flags to Brief"
            elif source == "[defaults]":
                hint = "move the text from [defaults] extra_flags to brief or brief_file"
            elif source.startswith("preset "):
                hint = f"move the text from {source}'s extra_flags to brief or brief_file"
            else:
                hint = "give the text with --brief, --brief-file or a handoff instead"
        super().__init__(EXTRA, problem, hint)


class HeldValue(Owned):
    """A passed-on value or config key a launch never passes on (`HELD_VALUES`,
    `HELD_KEYS`), though the harness takes the flag."""

    def __init__(self, harness: str, token: str):
        self.token = token
        problem, hint = HELD_WORDS[harness]
        Refused.__init__(self, None, f"{token}: {problem}", hint)


class ConfigKey(Refused):
    """A `config` item whose key sets what a row, the posture or an owner sets in the
    config object, where that row's own check can't see it (`refuse_config_keys`).
    `owner` is the words for what sets it: a row's name, the posture, or an owner."""

    code = "config-key"

    def __init__(self, key: str, owner: str):
        self.token = key
        super().__init__(None, f"the config key {key} sets what {owner} sets",
                         f"leave {key} out of the config row, and set it with its own "
                         "row or leave it to its owner")


class PostureKey(Owned):
    """A config override or setting whose key sets what a posture row sets, which the
    posture check can't see there."""

    def __init__(self, row: str, key: str, harness: str | None = None,
                 mode: str | None = None):
        self.token = key
        Refused.__init__(self, row, f"the config key {key} sets what the posture row "
                                    f"{row} sets, where the posture check can't see it",
                         _posture_hint(harness, row, key, mode))


class WrapperFlags(Refused):
    """Flags passed on to a launch with a comms identity whose harness binds its name
    through comms' wrapper. The launch runs that wrapper, whose grammar is its own
    and takes nothing past it."""

    code = "not-taken"

    def __init__(self, harness: str, tokens: Sequence[str]):
        self.harness = harness
        self.tokens = tuple(tokens)
        super().__init__(EXTRA, f"a {harness} launch with an identity can't pass on "
                                f"{' '.join(self.tokens)}",
                         f"leave the extra flags out: comms' {harness} wrapper (moxi "
                         f"comms {harness}) takes no other flags. Set what they set "
                         "with the rows, or launch without an identity")


class NoPassthrough(Refused):
    """Flags passed on to a harness whose catalog passes none on (`passthrough =
    false`)."""

    code = "no-passthrough"

    def __init__(self, harness: str, tokens: Sequence[str]):
        self.tokens = tuple(tokens)
        super().__init__(EXTRA, f"a {harness} launch passes no flags on, and was given "
                                f"{' '.join(self.tokens)}",
                         f"leave them out: the launcher passes nothing to {harness} but "
                         "the rows its catalog lists (moxi launcher catalog " + harness
                         + ")")


class HarnessNotReached(Refused):
    """An act on a harness's launch that its traits don't allow (`traits`): the launcher
    doesn't reach that part of its sessions, so it can't, say, resume or fork one.
    `act` is the act's words, after "the launcher doesn't"."""

    code = "harness-not-reached"

    def __init__(self, harness: str, act: str):
        self.harness, self.act = harness, act
        command = load(harness).command or harness
        super().__init__(None, f"the launcher doesn't {act} {harness} sessions",
                         f"a {harness} session is {command}'s own: use {command} itself in "
                         "a terminal")


class PlainHarness(HarnessNotReached):
    """An act on a plain harness's launch (`plain`): the launcher knows no session of
    one, so it can't resume, fork, relaunch, continue, keep warm or recycle it."""

    code = "plain-harness"


def not_reached(harness: str, act: str) -> HarnessNotReached:
    """The refusal of `act` on a `harness` launch, which its traits don't allow:
    `PlainHarness` for a plain harness, else `HarnessNotReached`. `act` is the act's words
    ("resume", "keep warm")."""
    return (PlainHarness(harness, act) if plain(harness)
            else HarnessNotReached(harness, act))


def refuse_wrapper_flags(harness: str, identity: object, tokens: Sequence[str]) -> None:
    """Raise `WrapperFlags` when a launch with a comms identity passes flags on and
    its harness binds its name through comms' wrapper (its `identity` trait)."""
    tokens = [str(token) for token in tokens or ()]
    if traits(harness).identity == "wrapper" and identity and tokens:
        raise WrapperFlags(harness, tokens)


def _option(row_name: str) -> str:
    """The launcher's option for a row: its name, dashed."""
    return "--" + row_name.replace("_", "-")


def _posture_hint(harness: str | None, row_name: str, token: str,
                  mode: str | None) -> str:
    """The hint for a posture set around its row: set the row with its own option, but
    only where the row is taken. In a mode that does not take it, the hint says so; with
    the mode not known yet, it names the commands that take it."""
    use = f"set {row_name} with {_option(row_name)} instead, so the posture check sees it"
    found = row(harness, row_name) if harness else None
    if found is None:
        return f"leave {token} out, and {use}"
    if mode is not None:
        if mode in found.modes:
            return f"leave {token} out, and {use}"
        return f"leave {token} out: {COMMANDS[harness, mode]} takes no {row_name} setting"
    taking = [m for m in MODES[harness] if m in found.modes]
    if len(taking) == len(MODES[harness]):
        return f"leave {token} out, and {use}"
    where = " or ".join(COMMANDS[harness, m] for m in taking)
    return (f"leave {token} out; where {row_name} is taken ({where}), set it with "
            f"{_option(row_name)} instead, so the posture check sees it")


class NeedsModule(Refused):
    """A row this install does not offer: a module it `requires` is not installed, or its
    `condition` does not hold here; or a value whose `when` needs are not met, or a row
    set without the row it is `offered_with`. `problem` and `hint` are the words, when
    the caller has them (`Row.unoffered`); else the row's first module is named."""

    code = "needs-module"

    def __init__(self, row: "Row", problem: str | None = None, hint: str | None = None):
        module = row.required[0] if row.required else MODULE
        super().__init__(row.name, problem or f"{row.name} needs {module}",
                         hint or f"install {names.distribution(module)}, or leave "
                                 f"{row.name} out")


# -- rows -----------------------------------------------------------------------------

def is_set(value: object) -> bool:
    """True when `value` sets its row: anything but None, "", false, [] and {}."""
    return not (value is None or value is False or value == "" or value == []
                or value == {})


def toml_literal(value: object) -> str:
    """`value` spelled as a TOML literal: a string quoted, a list bracketed."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(toml_literal(item) for item in value) + "]"
    # A JSON string is a TOML basic string but for DEL, which TOML wants escaped.
    return json.dumps(str(value), ensure_ascii=False).replace("\x7f", "\\u007f")


@dataclass(frozen=True)
class Spelling:
    """How one mode spells a row: the flag, and the template its value takes, if any."""

    flag: str
    value: str | None = None
    join: str | None = None

    def render(self, value: object, cwd: str | os.PathLike | None) -> str:
        if self.value is None:
            return str(value)
        if "{cwd_toml}" in self.value and cwd is None:
            raise ValueError(f"the spelling {self.flag} {self.value} needs the launch's "
                             "directory")
        fill = {"{value}": lambda: str(value), "{toml}": lambda: toml_literal(value),
                "{cwd_toml}": lambda: toml_literal(str(cwd))}
        # One pass, so a value that holds a placeholder's spelling stays as given.
        return _PLACEHOLDER.sub(lambda m: fill[m.group(0)](), self.value)

    def key_pattern(self) -> re.Pattern | None:
        """For a templated spelling, what the first part of a value token (before `=`)
        must look like for the token to set this row; None when the value is free."""
        if self.value is None:
            return None
        head = self.value.split("=", 1)[0]
        parts = re.split(f"({_PLACEHOLDER.pattern})", head)
        return re.compile("".join(".+" if part in PLACEHOLDERS else re.escape(part)
                                  for part in parts))


@dataclass(frozen=True)
class When:
    """What one value of an `enum` row needs besides the row's own needs: modules, a
    condition, the launch's target, and the words a launch that breaks it is refused
    with."""

    requires: tuple[str, ...] = ()
    condition: str | None = None
    target: str | None = None
    refused: str = ""
    hint: str = ""


@dataclass(frozen=True)
class Row:
    """One catalog row. `harness` is None for a launcher row. `requires` is one module's
    name, or a tuple of several, all needed (`required` is always the tuple). `shown_with`
    is always a tuple, empty when the row names none. `unset` is the value the row's file
    says sets nothing (an int row's `0` where its harness reads 0 as no value, a bool
    row's true where its flag turns a thing off), None when it names none."""

    name: str
    harness: str | None
    type: str
    default: object
    doc: str
    values: tuple | None = None
    env: str | None = None
    retired: str | None = None
    flag: str | None = None
    aliases: tuple = ()
    repeatable: bool = False
    optional_value: bool = False
    variadic: bool = False
    modes: Mapping[str, Spelling] = field(default_factory=lambda: MappingProxyType({}))
    items: str | None = None
    config_path: str | None = None
    owned: bool = False
    posture: bool = False
    since: str | None = None
    hidden: bool = False
    requires: str | tuple[str, ...] | None = None
    condition: str | None = None
    when: Mapping[str, When] = field(default_factory=lambda: MappingProxyType({}))
    retired_values: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    offered_with: str | None = None
    group: str | None = None
    sub: str | None = None
    label: str | None = None
    danger: tuple[str, ...] = ()
    asks_less: tuple[str, ...] | None = None
    carry: bool = True
    shown_with: tuple[str, ...] = ()
    typed_with: str | None = None
    look_up: str | None = None
    fork: str = "own"
    unset: object = None

    @property
    def required(self) -> tuple[str, ...]:
        """Every module the row needs, in the order the catalog names them."""
        if self.requires is None:
            return ()
        return (self.requires,) if isinstance(self.requires, str) else tuple(self.requires)

    @property
    def key(self) -> Key:
        """The row as a `moxi.config.Key`, read at use, for code that reads keys. A key
        names one module it needs: the row's first."""
        values = self.values if self.type == "enum" else None
        items = "str" if self.type == "list" else None
        return Key(name=self.name, value_type=self.type, default=self.default, doc=self.doc,
                   read="use", values=values, env=self.env, retired=self.retired,
                   needs=self.required[0] if self.required else None, items=items)

    @property
    def option(self) -> str:
        """The launcher's own option for the row, `--permission-mode`."""
        return "--" + self.name.replace("_", "-")

    @property
    def settable(self) -> bool:
        """A user may set the row, typed or in a preset: it is live and the launcher
        does not own it."""
        return self.retired is None and not self.owned

    def offered(self, available: Callable[[str], bool] | None = None,
                harness: str | None = None, target: object = None) -> bool:
        """The row is offered on this install: it is live, every module it needs is
        present, and its condition holds here, for `harness` when one is named, on
        `target` when one is (`linked`)."""
        if self.retired is not None:
            return False
        return self.unoffered(available, harness, target) is None

    def unoffered(self, available: Callable[[str], bool] | None = None,
                  harness: str | None = None,
                  target: object = None) -> tuple[str, str] | None:
        """Why a live row is not offered on this install, as a refusal's problem and
        hint, or None when it is: the first module it needs that is absent, else its
        condition's words. For a `harness` whose catalog names its `links`, a module
        outside them reads as absent first: a launch of it composes as if no other
        module were installed. Its links are those of a launch on `target`
        (`linked`): the file's own when `target` is None. A retired row reads None
        here; `check` refuses it."""
        avail = _available(available)
        links = linked(harness, target)
        if links is not None:
            for module in self.required:
                if module not in links:
                    return (f"{self.name} is not taken by {harness} launches",
                            f"leave {self.name} out: a {harness} launch uses "
                            + (", ".join(links) or "no other module"))
        for module in self.required:
            if not avail(module):
                return (f"{self.name} needs {module}",
                        f"install {names.distribution(module)}, or leave {self.name} out")
        if self.condition is not None:
            why = CONDITIONS[self.condition](harness)
            if why is not None:
                return f"{self.name} {why}", f"leave {self.name} out"
        return None

    def taken_on(self, available: Callable[[str], bool] | None = None,
                 harness: str | None = None) -> tuple[str, ...]:
        """The launch targets of `harness` (`launch_targets`) on which the live row is
        offered on this install, in the `target` row's order; empty when none is."""
        avail = _available(available)
        if self.retired is not None:
            return ()
        return tuple(target for target in launch_targets(harness)
                     if self.unoffered(avail, harness, target) is None)

    def untaken(self, available: Callable[[str], bool] | None = None,
                harness: str | None = None) -> tuple[str, str] | None:
        """Why no launch target of `harness` takes the live row, as a refusal's problem
        and hint, or None when one does (`taken_on`): the reason on the first target
        whose `links` name every module the row needs (a module absent, or its
        condition), else the reason with no target, the file's `links`."""
        avail = _available(available)
        if self.taken_on(avail, harness):
            return None
        for target in launch_targets(harness):
            links = linked(harness, target)
            if links is None or all(module in links for module in self.required):
                return self.unoffered(avail, harness, target)
        return self.unoffered(avail, harness)

    def spellings(self) -> frozenset[str]:
        """Every flag that sets the row in some mode, its aliases included."""
        flags = {spelling.flag for spelling in self.modes.values()}
        if self.flag:
            flags.add(self.flag)
        if self.flag in flags:
            flags.update(self.aliases)
        return frozenset(flags)

    def check(self, value: object) -> object:
        """`value` as this row's type, or `BadValue`: `Retired` for a retired row or a
        value it has retired. A path expands `~`, must then be absolute, and reads as a
        string; "" reads None."""
        if self.retired is not None:
            raise Retired(self.name, f"{self.name} is retired", self.retired)
        if isinstance(value, str) and value in self.retired_values:
            raise Retired(self.name, f"{self.name} {value} is retired",
                          self.retired_values[value])
        if self.optional_value and isinstance(value, bool):
            return value
        kind = self.type
        ok = {
            "bool": isinstance(value, bool),
            "int": isinstance(value, int) and not isinstance(value, bool),
            "float": isinstance(value, (int, float)) and not isinstance(value, bool),
            "list": isinstance(value, list),
        }.get(kind, isinstance(value, str))
        if not ok:
            want = {"int": "an int", "enum": "a string", "list": "a list"}.get(
                kind, f"a {kind}")
            if self.optional_value:
                want += " or true"
            raise BadValue(self.name, f"{self.name} is {_kind(value)}, not {want}",
                           f"set {self.name} to {want}{_choices(self)}")
        if kind == "float":
            return float(value)
        if kind == "enum" and value != "" and value not in self.values:
            raise BadValue(self.name, f"{self.name} cannot be {value!r}",
                           f"set it to one of {', '.join(map(repr, self.values))}")
        if kind == "path":
            return _path(self.name, value)
        if kind == "list":
            for i, item in enumerate(value):
                if not isinstance(item, str):
                    raise BadValue(self.name, f"{self.name} item {i + 1} is "
                                   f"{_kind(item)}, not a string",
                                   "make every item a string")
            if self.items == "path":
                return [_path(self.name, item) for item in value]
            if self.items == "setting":
                for item in value:
                    _, parsed = parse_setting(item, self.name)
                    if self.name == "permission" and parsed not in ("allow", "ask",
                                                                     "deny"):
                        raise BadValue(self.name, f"the setting {item!r} sets a "
                                       "permission to something other than allow, ask "
                                       "or deny", "set each permission item to "
                                                  "<tool>[.<pattern>]=allow, ask or deny")
                return list(value)
            return list(value)
        return value

    def sets(self, value: object) -> bool:
        """Whether `value` sets the row: it is set (`is_set`) and is not the value the
        row's file names as setting nothing (`unset`). A bool row whose unset value is
        true is set by false."""
        if self.type == "bool" and self.unset is not None:
            return isinstance(value, bool) and value is not self.unset
        return is_set(value) and not (self.unset is not None and value == self.unset)

    def tokens(self, mode: str, value: object, *, cwd: str | os.PathLike | None = None
               ) -> list[str]:
        """The tokens mode `mode` spells `value` as; [] when the value does not set the
        row (`sets`). Raises `KeyError` when the mode does not take the row."""
        spelling = self.modes[mode]
        if not spelling.flag:
            raise ValueError(f"row {self.name} is composed in its harness's config "
                             f"object, not spelled as a flag in mode {mode}")
        if not self.sets(value):
            return []
        if self.type == "bool":
            return [spelling.flag] + ([spelling.render(value, cwd)]
                                      if spelling.value is not None else [])
        if self.optional_value:
            if value is True:
                return [spelling.flag]
            return [f"{spelling.flag}={spelling.render(value, cwd)}"]
        if self.type == "list":
            items = [str(item) for item in value]
            if spelling.value is not None and "{toml}" in spelling.value:
                return [spelling.flag, spelling.render(items, cwd)]
            if spelling.join is not None:
                return [spelling.flag,
                        spelling.join.join(spelling.render(item, cwd) for item in items)]
            out: list[str] = []
            for item in items:
                out += [spelling.flag, spelling.render(item, cwd)]
            return out
        return [spelling.flag, spelling.render(value, cwd)]


@dataclass(frozen=True)
class Help:
    """One `--help` the catalog is checked against."""

    name: str
    command: tuple[str, ...]
    modes: tuple[str, ...]
    others: frozenset[str]


@dataclass(frozen=True)
class CompactionControl:
    """A mode's per-run control for its harness's automatic compaction
    (`compaction_off`): the words a launch adds after its rows (`args`) and the names it
    sets in the child's environment (`env`) while `compaction.enabled` is off."""

    args: tuple[str, ...] = ()
    env: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))


@dataclass(frozen=True)
class Mode:
    """One `[catalog.modes.<mode>]` table: how a refusal names the mode's command
    (`words`), and for a plain harness the words after its command (`args`), the launch
    targets that compose in it (`targets`), row values fixed for one of those targets
    (`target_values`), where the first turn goes (`prompt`: `argv`, `flag`, `file`, or
    None when the mode takes none), the flag a `flag` prompt's text or a `file` prompt's
    path follows (`prompt_flag`), the Moxi modules a launch on its targets uses in place
    of the file's (`links`, None when it names none) and, for any harness, its per-run
    compaction control (`compaction_off`, None when it has none)."""

    name: str
    words: str
    args: tuple[str, ...] = ()
    targets: tuple[str, ...] = ()
    target_values: Mapping[str, Mapping[str, object]] = field(
        default_factory=lambda: MappingProxyType({}))
    prompt: str | None = None
    prompt_flag: str | None = None
    compaction_off: CompactionControl | None = None
    links: tuple[str, ...] | None = None


@dataclass(frozen=True)
class Signin:
    """A harness's sign-in check, from its `[catalog.signin]` table: `status`, the status
    command's arguments after the found command; `login`, what the user runs to sign in;
    `env`, the harness's own sign-in names in the environment; `keychain`, per system,
    the keychain item that holds the sign-in there; `model_flag`, the flag the status
    command takes the launch's model with, None when it takes none."""

    status: tuple[str, ...]
    login: str
    env: tuple[str, ...] = ()
    keychain: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    model_flag: str | None = None


@dataclass(frozen=True)
class Traits:
    """What the launcher does with a harness's launched session, its comms name and its
    first turn's command line: its file's `[catalog.traits]`, each field one key of
    `TRAITS`. The defaults are each key's first value, a plain harness's answer."""

    agents: bool = False
    batch_prompt: bool = False
    cache: bool = False
    fork: bool = False
    identity: str = "none"
    resume: bool = False
    turns: str = "none"


@dataclass(frozen=True)
class TrustGit:
    """A plain harness's read rules for a linked worktree's git folders."""

    key: str
    allow: tuple[str, ...]


@dataclass(frozen=True)
class Trust:
    """A plain harness's folder-trust metadata: its session settings `flag`, the `key`
    holding trusted folders, the `saved` settings file read for the record, optional
    linked-worktree read rules and optional unattended-slot settings."""

    flag: str
    key: str
    saved: str
    git: TrustGit | None = None
    quiet: Mapping[str, object] = field(default_factory=lambda: MappingProxyType({}))


@dataclass(frozen=True)
class Catalog:
    """One parsed catalog file: a harness's rows, or the launcher's (`harness` is
    `LAUNCHER`). A harness's file also says, in its `[catalog]` table, how its launches
    are made: `modes`, its `[catalog.modes.*]` tables in file order; `composer`, `plain`
    for the general composer or None for the harness's own; `command`, the program a plain
    launch runs; `links`, the Moxi modules its launches use (None for every one);
    `passthrough`, whether unknown flags pass on; `reach`, the path-list row that takes
    folders the launcher tells a plain harness it may write;
    `env_remove`, the names taken out of the child's environment; `trust_env`, the names
    and values a plain launch outside ACP can set to trust its folder; `search`, per system,
    the folders its installers use; `background_stop_line`, the compiled pattern of the
    line it logs when it stops background work at its run's end; `signin`, how its
    sign-in is read; `traits`, what the launcher does with its launched session
    (`Traits`); and `trust`, how a plain harness settles folder trust (each None when its
    file says nothing of it)."""

    harness: str
    rows: Mapping[str, Row]
    source: str
    checked: str | None = None
    helps: tuple[Help, ...] = ()
    modes: Mapping[str, Mode] = field(default_factory=lambda: MappingProxyType({}))
    composer: str | None = None
    command: str | None = None
    links: tuple[str, ...] | None = None
    passthrough: bool = True
    reach: str | None = None
    env_remove: tuple[str, ...] = ()
    trust_env: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    search: Mapping[str, tuple[str, ...]] = field(
        default_factory=lambda: MappingProxyType({}))
    background_stop_line: re.Pattern[str] | None = None
    signin: Signin | None = None
    traits: Traits = field(default_factory=Traits)
    trust: Trust | None = None

    def __getitem__(self, name: str) -> Row:
        return self.rows[name]

    def __contains__(self, name: object) -> bool:
        return name in self.rows

    def __iter__(self):
        return iter(self.rows.values())

    def offered(self, available: Callable[[str], bool] | None = None,
                harness: str | None = None, target: object = None) -> dict[str, Row]:
        """The rows a user may set on this install, for a `harness` launch when one is
        named, on `target` when one is (`linked`), by name."""
        avail = _available(available)
        return {row.name: row for row in self
                if row.settable and row.offered(avail, harness, target)}

    def offered_somewhere(self, available: Callable[[str], bool] | None = None,
                          harness: str | None = None) -> dict[str, Row]:
        """The rows a user may set on this install for a `harness` launch on some
        launch target of it (`Row.taken_on`), by name."""
        avail = _available(available)
        return {row.name: row for row in self
                if row.settable and row.taken_on(avail, harness)}


# -- loading --------------------------------------------------------------------------

@cache
def load(harness: str) -> Catalog:
    """The shipped catalog of `harness`, read and checked once per process."""
    if harness not in HARNESSES:
        raise ValueError(f"no catalog for harness {harness!r}; the harnesses are "
                         f"{', '.join(HARNESSES)}")
    catalog = _read(harness)
    clash = sorted(name for name, row in catalog.rows.items()
                   if name in launcher().rows and not row.owned)
    if clash:
        raise CatalogError(catalog.source, clash[0], "shares its name with a launcher row; "
                           "only an owned row may, and takes the launcher row's value")
    return catalog


@cache
def launcher() -> Catalog:
    """The launcher's own rows, read and checked once per process."""
    return _read(LAUNCHER)


def plain(harness: object) -> bool:
    """Whether `harness` is a plain harness: one the general composer composes from its
    catalog alone (`composer = "plain"`). False for a name no catalog ships."""
    return harness in HARNESSES and load(str(harness)).composer == PLAIN


def traits(harness: object) -> Traits:
    """What the launcher does with a `harness` launch's session, its comms name and its
    first turn's command line: its catalog's `[catalog.traits]`. A name no catalog ships
    (a turns session that names no harness, or one the launcher never launched) gets
    `UNSHIPPED_TRAITS`."""
    return load(str(harness)).traits if harness in HARNESSES else UNSHIPPED_TRAITS


#: The target whose launches run under turns' shared ACP host, whatever their harness.
ACP_TARGET = "acp"


def turns_by(harness: object, target: object = None) -> str:
    """How turns finds a launch's session: `host` for any launch on the `acp` target,
    whose session turns' ACP host serves and is found by that host's process whatever
    the harness's traits say; otherwise the harness's `traits().turns`."""
    return "host" if target == ACP_TARGET else traits(harness).turns


def names_by(harness: object, target: object = None) -> str:
    """How a `harness` launch on `target` gets its comms name: `wrapper` for any launch on
    the `acp` target, whose name comms' ACP wrapper binds whatever the harness's traits
    say; otherwise the harness's `traits().identity` (`none`, `own` or `wrapper`)."""
    return "wrapper" if target == ACP_TARGET else traits(harness).identity


def named_on(harness: object) -> tuple[str, ...]:
    """The launch targets on which a `harness` launch takes a comms name (`names_by`), in
    the `target` row's order: of those it may run on (`launch_targets`), `acp` only when
    its catalog has an `acp` mode, as the catalog of every harness turns' ACP host
    serves does."""
    has_acp = harness in HARNESSES and ACP_TARGET in load(str(harness)).modes
    return tuple(target for target in launch_targets(harness)
                 if (has_acp if target == ACP_TARGET
                     else names_by(harness, target) != "none"))


def linked(harness: object, target: object = None) -> tuple[str, ...] | None:
    """The Moxi modules a `harness` launch on `target` uses: the `links` of the mode that
    takes `target` when that mode names its own, else the file's `links`, which a
    `target` of None, one no mode takes, or a value that is no target also gets. None
    when it uses every one, or names no shipped harness."""
    if harness not in HARNESSES:
        return None
    cat = load(str(harness))
    if target is not None:
        for mode in cat.modes.values():
            if mode.links is not None and target in mode.targets:
                return mode.links
    return cat.links


def launch_targets(harness: object) -> tuple[str, ...]:
    """The launch targets a `harness` launch may run on, in the `target` row's order:
    for a plain harness those its modes take, for any other harness, or a name no
    catalog ships, every value of the `target` row."""
    every = tuple(launcher()["target"].values)
    if not plain(harness):
        return every
    taken = {target for mode in load(str(harness)).modes.values()
             for target in mode.targets}
    return tuple(target for target in every if target in taken)


def passes_on(harness: str) -> bool:
    """Whether a `harness` launch passes flags the catalog doesn't know on after `--`
    (`passthrough`)."""
    return load(harness).passthrough


def offered(harness: str, available: Callable[[str], bool] | None = None,
            target: object = None) -> dict[str, Row]:
    """Every row a user may set for a `harness` launch on this install, on `target` when
    one is named (`linked`): the launcher's rows, then the harness's, by name."""
    avail = _available(available)
    return {**launcher().offered(avail, harness, target),
            **load(harness).offered(avail, harness, target)}


def offered_somewhere(harness: str, available: Callable[[str], bool] | None = None
                      ) -> dict[str, Row]:
    """Every row a user may set for a `harness` launch on this install on some launch
    target of it (`Row.taken_on`): the launcher's rows, then the harness's, by name. A
    reader that knows no target yet asks this; the launch is refused a row its own
    target doesn't take once that is settled."""
    avail = _available(available)
    return {**launcher().offered_somewhere(avail, harness),
            **load(harness).offered_somewhere(avail, harness)}


def row(harness: str, name: str) -> Row | None:
    """The row `name` a `harness` launch reads: a launcher row, else the harness's;
    None when neither has it."""
    if name in launcher():
        return launcher()[name]
    return load(harness).rows.get(name)


def unset(row_: Row) -> object:
    """The value that leaves `row_` unset: the one its file names (`Row.unset`); else
    false for a bool, or a string row whose default is false; [] for a list; "" for any
    other string or a path; the default for the rest, an `enum` row's default being its
    value that sets nothing."""
    if row_.unset is not None:
        return row_.unset
    if row_.type == "list":
        return []
    if row_.type == "bool" or (row_.type == "string" and row_.default is False):
        return False
    if row_.type in ("string", "path"):
        return ""
    return row_.default


def forked(harness: str, values: Mapping[str, object]) -> dict[str, object]:
    """A fork's values from its parent's recorded `values`, by each row's `fork` class:
    a `copy` row as the parent ran it, a `drop` row unset (`unset`), an `own` row left
    out for the fork's launch to compose again. A value that names no row of the
    launcher or of `harness` is kept as it is. Retired rows and values go first
    (`drop_retired`)."""
    out: dict[str, object] = {}
    for name, value in drop_retired(harness, values)[0].items():
        found = row(harness, name)
        if found is None or found.fork == "copy":
            out[name] = value
        elif found.fork == "drop":
            out[name] = unset(found)
    return out


def drop_retired(harness: str, values: Mapping[str, object]
                 ) -> tuple[dict[str, object], list[str]]:
    """Recorded `values` as a replay or a fork takes them, and the warnings: a value of a
    retired row is dropped, quietly; a value a live row has retired (`retired_values`)
    becomes the row's unset value, with one warning naming it."""
    out: dict[str, object] = {}
    warnings: list[str] = []
    for name, value in values.items():
        found = row(harness, name)
        if found is not None and found.retired is not None:
            continue
        if found is not None and isinstance(value, str) and value in found.retired_values:
            out[name] = unset(found)
            warnings.append(f"{name} {value} is not applied: "
                            f"{found.retired_values[value]}")
            continue
        out[name] = value
    return out, warnings


def _read(name: str) -> Catalog:
    source, text = _text(name)
    return parse_text(text, harness=name, source=source)


def _text(name: str) -> tuple[str, str]:
    """A shipped catalog file's name, for a refusal, and its text."""
    from importlib.resources import files

    source = f"{__package__}/catalog/{name}.toml"
    try:
        text = files(__package__).joinpath("catalog", f"{name}.toml").read_text(
            encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise CatalogError(source, None, f"cannot be read ({exc}); reinstall the "
                           "launcher") from None
    return source, text


def parse_text(text: str, *, harness: str, source: str = "catalog") -> Catalog:
    """Read one catalog file's text. `harness` is a harness name, or `LAUNCHER` for the
    launcher's rows. Raises `CatalogError` on anything the format does not allow."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise CatalogError(source, None, f"is not valid TOML ({exc})") from None
    meta = data.pop("catalog", None)
    if harness == LAUNCHER and meta is not None:
        raise CatalogError(source, None, "the launcher's rows take no [catalog] table")
    mode_names = () if harness == LAUNCHER else _mode_names(meta, harness, source)
    composer = meta.get("composer") if isinstance(meta, dict) else None
    rows = {}
    for name, spec in data.items():
        rows[name] = _row(name, spec, harness, source, mode_names, composer)
    if harness == LAUNCHER:
        for row_ in rows.values():
            if row_.offered_with is not None and row_.offered_with not in rows:
                raise CatalogError(source, row_.name, f"is offered_with "
                                   f"{row_.offered_with!r}, which is not a launcher row")
        return Catalog(LAUNCHER, MappingProxyType(rows), source)
    fields_ = _meta(meta, harness, source, mode_names, rows)
    fields_["modes"] = _check_target_values(fields_["modes"], rows, source)
    catalog = Catalog(harness, MappingProxyType(rows), source, **fields_)
    covered = {mode for help_ in catalog.helps for mode in help_.modes}
    if covered != {m for m in mode_names if m != "host"}:
        raise CatalogError(source, None, "its [catalog.help] tables do not cover every "
                           "mode but host exactly once")
    return catalog


#: The `[catalog]` table's fields.
META_FIELDS = ("harness", "checked", "help", "composer", "command", "links",
               "passthrough", "reach", "env_remove", "background_stop_line", "modes",
               "search", "signin", "traits", "trust", "trust_env")
#: The keys of `[catalog.traits]`, each with the values it takes; an absent key takes
#: its first value (`Traits`, whose fields document each one).
TRAITS: Mapping[str, tuple[object, ...]] = MappingProxyType({
    "agents": (False, True),
    "batch_prompt": (False, True),
    "cache": (False, True),
    "fork": (False, True),
    "identity": ("none", "own", "wrapper"),
    "resume": (False, True),
    "turns": ("none", "session-id", "host"),
})
#: The traits of a harness no catalog ships: a session turns found by its session id,
#: which every launcher site reads as it reads one it launched with every trait on.
UNSHIPPED_TRAITS = Traits(agents=True, batch_prompt=True, cache=True, fork=True,
                          identity="own", resume=True, turns="session-id")
#: The systems `[catalog.search]` and `[catalog.signin.keychain]` name.
SYSTEMS = ("linux", "macos", "windows")
#: The fields of `[catalog.signin]`.
SIGNIN_FIELDS = ("status", "login", "env", "keychain", "model_flag")
#: Required and optional fields of `[catalog.trust]`.
TRUST_FIELDS = (
    "flag",
    "git",
    "key",
    "quiet",
    "saved",
)
TRUST_REQUIRED_FIELDS = (
    "flag",
    "key",
    "saved",
)
#: Fields of `[catalog.trust.git]` and `[catalog.trust.quiet]`.
TRUST_GIT_FIELDS = (
    "allow",
    "key",
)
TRUST_QUIET_FIELDS = ("showFeedbackSurvey",)
#: A linked-worktree rule is one read of one folder supplied by the launcher.
TRUST_GIT_ALLOW = re.compile(r"read_file\(\{(dotgit|common)\}\)")
#: The fields of one `[catalog.modes.<mode>]` table; a harness with its own composer
#: takes `words` and `compaction_off` alone (`OWN_MODE_FIELDS`).
MODE_FIELDS = (
    "args",
    "compaction_off",
    "links",
    "prompt",
    "prompt_flag",
    "target_values",
    "targets",
    "words",
)
#: The fields of a `[catalog.modes.<mode>]` table of a harness with its own composer.
OWN_MODE_FIELDS = ("compaction_off", "words")
#: The fields of a mode's `compaction_off` table.
COMPACTION_FIELDS = ("args", "env")
#: The composer a plain harness names: the general one, `compose/plain.py`.
PLAIN = "plain"
#: Where a plain mode puts a launch's first turn (`prompt`): the first word after its
#: `args`, the word after `prompt_flag`, or a run file whose path follows `prompt_flag`.
PROMPTS = ("argv", "file", "flag")
_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _mode_names(meta, harness: str, source: str) -> tuple[str, ...]:
    """The modes a harness file's rows may name: its `[catalog.modes.*]` tables, in file
    order, or the shipped harness's modes when the text has none (a test's catalog)."""
    tables = meta.get("modes") if isinstance(meta, dict) else None
    if tables is None:
        if harness in HARNESSES:
            return tuple(MODES[harness])
        raise CatalogError(source, None, "[catalog] has no modes tables")
    if not isinstance(tables, dict) or not tables:
        raise CatalogError(source, None, "[catalog] modes is not a table of mode tables")
    for mode in tables:
        if not _NAME.fullmatch(mode):
            raise CatalogError(source, None, f"[catalog.modes.{mode}] is not a mode name: "
                                             "lower-case letters, digits and _")
    return tuple(tables)


def _mode_tables(raw, composer: str | None, bad) -> dict[str, Mode]:
    """A harness file's `[catalog.modes.*]` tables, checked: each names its command's
    `words` and may give its harness's per-run compaction control; a plain harness's
    also its `targets`, its `args`, where its first turn goes and the `links` its
    launches use, a list of distinct module names, at least one. No target composes in
    two modes."""
    plain = composer == PLAIN
    out: dict[str, Mode] = {}
    seen: dict[str, str] = {}
    for name, spec in (raw or {}).items():
        where = f"[catalog.modes.{name}]"
        allowed = MODE_FIELDS if plain else OWN_MODE_FIELDS
        if not isinstance(spec, dict) or set(spec) - set(allowed):
            raise bad(f"{where} takes only {', '.join(allowed)}")
        words = spec.get("words")
        if not isinstance(words, str) or not words.strip() or "\n" in words:
            raise bad(f"{where} has no words: how a refusal names its command")
        if not plain:
            out[name] = Mode(name, words,
                             compaction_off=_compaction_control(spec, where, bad))
            continue
        args, targets = spec.get("args", []), spec.get("targets")
        if not _str_list(args):
            raise bad(f"{where} args is not a list of strings")
        if not _str_list(targets) or not targets or len(set(targets)) != len(targets):
            raise bad(f"{where} targets is not a list of distinct target names")
        for target in targets:
            if target in seen:
                raise bad(f"{where} names target {target}, which mode {seen[target]} "
                          "names too")
            seen[target] = name
        target_values = spec.get("target_values", {})
        if not isinstance(target_values, dict):
            raise bad(f"{where} target_values is not a table by target")
        fixed: dict[str, Mapping[str, object]] = {}
        for target, values in target_values.items():
            if target not in targets:
                raise bad(f"{where} target_values names target {target}, which the mode "
                          "does not take")
            if not isinstance(values, dict) or not values:
                raise bad(f"{where} target_values.{target} is not a nonempty table of "
                          "row values")
            if not all(isinstance(row_name, str) and _NAME.fullmatch(row_name)
                       for row_name in values):
                raise bad(f"{where} target_values.{target} has a name that is not a row "
                          "name")
            fixed[target] = MappingProxyType(dict(values))
        prompt, prompt_flag = spec.get("prompt"), spec.get("prompt_flag")
        if prompt is not None and prompt not in PROMPTS:
            raise bad(f"{where} prompt is {prompt!r}; use one of {', '.join(PROMPTS)}, "
                      "or leave it out for a mode that takes no first turn")
        if (prompt in ("file", "flag")) != (prompt_flag is not None):
            raise bad(f"{where} has a prompt_flag exactly when its prompt is file or flag")
        if prompt_flag is not None and not (isinstance(prompt_flag, str)
                                            and _FLAG.fullmatch(prompt_flag)):
            raise bad(f"{where} prompt_flag {prompt_flag!r} is not a flag")
        links = spec.get("links")
        if links is not None and (not _str_list(links) or len(set(links)) != len(links)
                                  or not all(names.is_module_name(m) for m in links)):
            raise bad(f"{where} links is not a list of distinct module names")
        if links is not None and not links:
            raise bad(f"{where} links names no module; leave it out for the file's links")
        out[name] = Mode(name=name, words=words, args=tuple(args), targets=tuple(targets),
                         target_values=MappingProxyType(fixed), prompt=prompt,
                         prompt_flag=prompt_flag,
                         compaction_off=_compaction_control(spec, where, bad),
                         links=None if links is None else tuple(links))
    return out


def _compaction_control(spec: Mapping, where: str, bad) -> CompactionControl | None:
    """A mode table's `compaction_off`, checked: a nonempty table of `args`, a list
    of words, and `env`, a table of environment names to string values; None when the
    table has none."""
    raw = spec.get("compaction_off")
    if raw is None:
        return None
    if not isinstance(raw, dict) or not raw or set(raw) - set(COMPACTION_FIELDS):
        raise bad(f"{where} compaction_off is not a table of "
                  f"{' and '.join(COMPACTION_FIELDS)}")
    args, env = raw.get("args", []), raw.get("env", {})
    if not _str_list(args) or not all(arg.strip() for arg in args):
        raise bad(f"{where} compaction_off.args is not a list of words")
    if not isinstance(env, dict) or not all(
            isinstance(name, str) and _ENV_NAME.fullmatch(name) and isinstance(value, str)
            for name, value in env.items()):
        raise bad(f"{where} compaction_off.env is not a table of environment names to "
                  "strings")
    if not args and not env:
        raise bad(f"{where} compaction_off sets neither args nor env")
    return CompactionControl(args=tuple(args), env=MappingProxyType(dict(env)))


def _check_target_values(tables: Mapping[str, Mode], rows: Mapping[str, Row],
                         source: str) -> Mapping[str, Mode]:
    """Check and normalize each target-specific value against the row it fixes."""
    checked_tables: dict[str, Mode] = {}
    for mode in tables.values():
        fixed: dict[str, Mapping[str, object]] = {}
        for target, values in mode.target_values.items():
            checked_values: dict[str, object] = {}
            for name, value in values.items():
                row_ = rows.get(name)
                where = f"[catalog.modes.{mode.name}] target_values.{target}.{name}"
                if row_ is None:
                    raise CatalogError(source, None, f"{where} names no harness row")
                if mode.name not in row_.modes:
                    raise CatalogError(source, None,
                                       f"{where} names a row the mode does not take")
                if row_.owned or row_.posture:
                    raise CatalogError(source, None,
                                       f"{where} cannot fix an owned or posture row")
                try:
                    checked = row_.check(value)
                except Refused as exc:
                    raise CatalogError(source, None,
                                       f"{where} is not a valid row value ({exc})") from None
                if not row_.sets(checked):
                    raise CatalogError(source, None, f"{where} does not set the row")
                checked_values[name] = checked
            fixed[target] = MappingProxyType(checked_values)
        checked_tables[mode.name] = replace(
            mode, target_values=MappingProxyType(fixed))
    return MappingProxyType(checked_tables)


def _meta(meta, harness, source, mode_names: Sequence[str], rows: Mapping[str, Row]) -> dict:
    """The `[catalog]` table's fields, as `Catalog` takes them."""
    def bad(problem):
        return CatalogError(source, None, problem)

    if not isinstance(meta, dict):
        raise bad("lacks its [catalog] table")
    unknown = sorted(set(meta) - set(META_FIELDS))
    if unknown:
        raise bad(f"[catalog] has unknown field(s) {', '.join(unknown)}")
    if meta.get("harness") != harness:
        raise bad(f"[catalog] names harness {meta.get('harness')!r}, not {harness!r}")
    composer = meta.get("composer")
    if composer is not None and composer != PLAIN:
        raise bad(f"[catalog] composer is {composer!r}; a harness with a composer of its "
                  f"own leaves it out, and any other names {PLAIN!r}")
    program = meta.get("command")
    if composer == PLAIN:
        if not (isinstance(program, str) and program.strip()
                and not re.search(r"[\s/\\]", program)):
            raise bad("[catalog] command is not a program's name, which a plain harness "
                      "needs")
    elif program is not None:
        raise bad("[catalog] has a command, which only a plain harness takes")
    if composer == PLAIN and "modes" not in meta:
        raise bad("[catalog] has no modes tables, which a plain harness needs")
    tables = _mode_tables(meta.get("modes"), composer, bad)
    links = meta.get("links")
    if links is not None and (not _str_list(links) or len(set(links)) != len(links)
                              or not all(names.is_module_name(m) for m in links)):
        raise bad("[catalog] links is not a list of distinct module names")
    passthrough = meta.get("passthrough", True)
    if not isinstance(passthrough, bool):
        raise bad(f"[catalog] passthrough is {passthrough!r}, not a bool")
    reach = meta.get("reach")
    if reach is not None:
        if composer != PLAIN:
            raise bad("[catalog] reach is only for a plain harness")
        if not isinstance(reach, str) or reach not in rows:
            raise bad(f"[catalog] reach {reach!r} names no harness row")
        reach_row = rows[reach]
        if reach_row.type != "list" or reach_row.items != "path":
            raise bad(f"[catalog] reach {reach!r} is not a list of paths")
    env_remove = meta.get("env_remove", [])
    if not _str_list(env_remove) or not all(_ENV_NAME.fullmatch(n) for n in env_remove):
        raise bad("[catalog] env_remove is not a list of environment names")
    trust_env = meta.get("trust_env", {})
    if not isinstance(trust_env, dict) or not all(
            isinstance(n, str) and _ENV_NAME.fullmatch(n) and isinstance(v, str)
            for n, v in trust_env.items()):
        raise bad("[catalog] trust_env is not a table of environment names and their "
                  "values")
    if trust_env and composer != PLAIN:
        raise bad("[catalog] trust_env is only for a plain harness")
    stop_line = meta.get("background_stop_line")
    if stop_line is not None:
        if not isinstance(stop_line, str) or not stop_line.strip():
            raise bad("[catalog] background_stop_line is not a regular expression")
        try:
            stop_line = re.compile(stop_line)
        except re.error as exc:
            raise bad("[catalog] background_stop_line is not a regular expression "
                      f"({exc})") from None
    checked = meta.get("checked")
    if checked is not None and not (isinstance(checked, str)
                                    and _VERSION.fullmatch(checked)):
        raise bad(f"[catalog] checked {checked!r} is not a version")
    helps = []
    seen_modes: set = set()
    for name, spec in (meta.get("help") or {}).items():
        if not isinstance(spec, dict) or set(spec) - {"command", "modes", "others"}:
            raise bad(f"[catalog.help.{name}] takes only command, modes and others")
        command, modes = spec.get("command"), spec.get("modes")
        others = spec.get("others", [])
        if not _str_list(command) or not command:
            raise bad(f"[catalog.help.{name}] command is not a list of strings")
        if (not _str_list(modes) or not modes or "host" in modes
                or set(modes) - set(mode_names) or seen_modes & set(modes)):
            raise bad(f"[catalog.help.{name}] modes must be {harness}'s modes, host "
                      "excluded, each in one help")
        seen_modes.update(modes)
        if not _str_list(others) or not all(_FLAG.fullmatch(f) for f in others):
            raise bad(f"[catalog.help.{name}] others is not a list of flags")
        helps.append(Help(name, tuple(command), tuple(modes), frozenset(others)))
    trust = _trust(meta.get("trust"), tuple(helps), tables, rows, composer, bad)
    return {"checked": checked, "helps": tuple(helps),
            "modes": MappingProxyType(tables), "composer": composer, "command": program,
            "links": None if links is None else tuple(links),
            "passthrough": passthrough, "reach": reach, "env_remove": tuple(env_remove),
            "trust_env": MappingProxyType(dict(trust_env)),
            "background_stop_line": stop_line,
            "search": _search(meta.get("search"), bad),
            "signin": _signin(meta.get("signin"), bad),
            "traits": _traits(meta.get("traits"), composer, bad), "trust": trust}


def _traits(raw, composer: str | None, bad) -> Traits:
    """`[catalog.traits]`, checked: each key one of `TRAITS`, with one of its values; none
    in a plain harness's file."""
    if raw is None:
        return Traits()
    if composer == PLAIN:
        raise bad("[catalog.traits] is not taken with composer = \"plain\": the launcher "
                  "reaches nothing of a plain harness's sessions")
    if not isinstance(raw, dict):
        raise bad("[catalog.traits] is not a table")
    unknown = sorted(set(raw) - set(TRAITS))
    if unknown:
        raise bad(f"[catalog.traits] has unknown key(s) {', '.join(unknown)}; the keys are "
                  f"{', '.join(TRAITS)}")
    for key, value in raw.items():
        if not any(type(value) is type(v) and value == v for v in TRAITS[key]):
            raise bad(f"[catalog.traits] {key} is {value!r}; use one of "
                      f"{', '.join(toml_literal(v) for v in TRAITS[key])}")
    return Traits(**raw)


def _trust(raw, helps: Sequence[Help], modes: Mapping[str, Mode], rows: Mapping[str, Row],
           composer: str | None, bad) -> Trust | None:
    """`[catalog.trust]`, checked against the flags its help tables expect."""
    if raw is None:
        return None
    if composer != PLAIN:
        raise bad("[catalog] trust is only for a plain harness")
    if not isinstance(raw, dict):
        raise bad("[catalog.trust] is not a table")
    unknown = sorted(set(raw) - set(TRUST_FIELDS))
    missing = sorted(set(TRUST_REQUIRED_FIELDS) - set(raw))
    if unknown:
        raise bad(f"[catalog.trust] has unknown field(s) {', '.join(unknown)}")
    if missing:
        raise bad(f"[catalog.trust] lacks field(s) {', '.join(missing)}")
    if not all(isinstance(raw[name], str) and raw[name]
               for name in TRUST_REQUIRED_FIELDS):
        raise bad("[catalog.trust] flag, key and saved are not nonempty strings")
    flag = raw["flag"]
    if not _FLAG.fullmatch(flag):
        raise bad(f"[catalog.trust] flag {flag!r} is not a flag")
    saved = raw["saved"]
    if not (Path(saved).is_absolute() or saved == "~"
            or saved.startswith(("~/", "~\\"))):
        raise bad(f"[catalog.trust] saved {saved!r} is not an absolute path or one "
                  "starting with ~")
    expected = {
        spelling.flag
        for help_ in helps
        for mode in help_.modes
        for row_ in rows.values()
        for spelling in [row_.modes.get(mode)]
        if spelling is not None
    }
    if flag not in expected:
        raise bad(f"[catalog.trust] flag {flag!r} is not expected by its help tables")
    for mode in modes.values():
        if "slot" not in mode.targets:
            continue
        carries_flag = any(
            (spelling := row_.modes.get(mode.name)) is not None
            and spelling.flag == flag
            for row_ in rows.values())
        if not carries_flag:
            raise bad(f"[catalog.trust] flag {flag!r} has no row in slot mode "
                      f"{mode.name!r}")
    git = _trust_git(raw.get("git"), bad)
    quiet = _trust_quiet(raw.get("quiet"), bad)
    return Trust(flag=flag, key=raw["key"], saved=saved, git=git, quiet=quiet)


def _trust_git(raw, bad) -> TrustGit | None:
    """`[catalog.trust.git]`, limited to reads of launcher-supplied folders."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise bad("[catalog.trust.git] is not a table")
    unknown = sorted(set(raw) - set(TRUST_GIT_FIELDS))
    missing = sorted(set(TRUST_GIT_FIELDS) - set(raw))
    if unknown:
        raise bad(f"[catalog.trust.git] has unknown field(s) {', '.join(unknown)}")
    if missing:
        raise bad(f"[catalog.trust.git] lacks field(s) {', '.join(missing)}")
    key, allow = raw["key"], raw["allow"]
    if not isinstance(key, str) or not key:
        raise bad("[catalog.trust.git] key is not a nonempty string")
    if not _str_list(allow) or not allow:
        raise bad("[catalog.trust.git] allow is not a nonempty list of strings")
    for template in allow:
        if TRUST_GIT_ALLOW.fullmatch(template) is None:
            raise bad(f"[catalog.trust.git] allow template {template!r} is not one "
                      "read_file of dotgit or common")
    return TrustGit(key=key, allow=tuple(allow))


def _trust_quiet(raw, bad) -> Mapping[str, object]:
    """`[catalog.trust.quiet]`, the unattended slot values the launcher supplies."""
    if raw is None:
        return MappingProxyType({})
    if not isinstance(raw, dict):
        raise bad("[catalog.trust.quiet] is not a table")
    unknown = sorted(set(raw) - set(TRUST_QUIET_FIELDS))
    missing = sorted(set(TRUST_QUIET_FIELDS) - set(raw))
    if unknown:
        raise bad(f"[catalog.trust.quiet] has unknown field(s) {', '.join(unknown)}")
    if missing:
        raise bad(f"[catalog.trust.quiet] lacks field(s) {', '.join(missing)}")
    if not isinstance(raw["showFeedbackSurvey"], bool):
        raise bad("[catalog.trust.quiet] showFeedbackSurvey is not a bool")
    return MappingProxyType(dict(raw))



def _search(raw, bad) -> Mapping[str, tuple[str, ...]]:
    """`[catalog.search]`, checked: per system, a list of folders."""
    if raw is None:
        return MappingProxyType({})
    if not isinstance(raw, dict) or set(raw) - set(SYSTEMS):
        raise bad(f"[catalog.search] takes only {', '.join(SYSTEMS)}")
    for system, search_dirs in raw.items():
        if not _str_list(search_dirs) or not all(f.strip() for f in search_dirs):
            raise bad(f"[catalog.search] {system} is not a list of folders")
    return MappingProxyType({system: tuple(search_dirs) for system, search_dirs in raw.items()})


def _signin(raw, bad) -> Signin | None:
    """`[catalog.signin]`, checked, or None when the file has none."""
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - set(SIGNIN_FIELDS):
        raise bad(f"[catalog.signin] takes only {', '.join(SIGNIN_FIELDS)}")
    status, login = raw.get("status"), raw.get("login")
    if not _str_list(status) or not status:
        raise bad("[catalog.signin] status is not a list of the status command's "
                  "arguments")
    if not isinstance(login, str) or not login.strip():
        raise bad("[catalog.signin] login is not the command the user runs to sign in")
    env = raw.get("env", [])
    if not _str_list(env) or not all(_ENV_NAME.fullmatch(n) for n in env):
        raise bad("[catalog.signin] env is not a list of environment names")
    keychain = raw.get("keychain", {})
    if (not isinstance(keychain, dict) or set(keychain) - set(SYSTEMS)
            or not all(isinstance(v, str) and v.strip() for v in keychain.values())):
        raise bad("[catalog.signin.keychain] is not a table of systems, each a keychain "
                  "item's name")
    model_flag = raw.get("model_flag")
    if model_flag is not None and (not isinstance(model_flag, str)
                                   or not model_flag.startswith("-")):
        raise bad("[catalog.signin] model_flag is not the flag the status command takes "
                  "a model with")
    return Signin(tuple(status), login, tuple(env), MappingProxyType(dict(keychain)),
                  model_flag)


@cache
def _shipped_modes() -> tuple[Mapping, Mapping]:
    """`MODES` and `COMMANDS`, read from each shipped harness file's `[catalog.modes.*]`
    tables."""
    modes: dict[str, tuple[str, ...]] = {}
    commands: dict[tuple[str, str], str] = {}
    for harness in HARNESSES:
        source, text = _text(harness)
        try:
            meta = tomllib.loads(text).get("catalog")
        except tomllib.TOMLDecodeError as exc:
            raise CatalogError(source, None, f"is not valid TOML ({exc})") from None
        if not isinstance(meta, dict) or not isinstance(meta.get("modes"), dict):
            raise CatalogError(source, None, "[catalog] has no modes tables")

        def bad(problem, source=source):
            return CatalogError(source, None, problem)

        tables = _mode_tables(meta["modes"], meta.get("composer"), bad)
        modes[harness] = tuple(tables)
        commands.update({(harness, name): mode.words for name, mode in tables.items()})
    return MappingProxyType(modes), MappingProxyType(commands)


def _row(name, spec, harness, source, mode_names: Sequence[str] = (),
         composer: str | None = None) -> Row:
    def bad(problem):
        return CatalogError(source, name, problem)

    if not _NAME.fullmatch(name):
        raise bad("is not a row name: lower-case letters, digits and _")
    if not isinstance(spec, dict):
        raise bad("is a value, not a row's table")
    unknown = sorted(set(spec) - set(FIELDS))
    if unknown:
        raise bad(f"has unknown field(s) {', '.join(unknown)}")
    if "retired" in spec:
        return _retired_row(name, spec, harness, bad)
    for required in ("type", "default", "doc"):
        if required not in spec:
            raise bad(f"lacks {required}")
    kind, doc, default = spec["type"], spec["doc"], spec["default"]
    if kind not in TYPES:
        raise bad(f"has type {kind!r}; use one of {', '.join(TYPES)}")
    if not isinstance(doc, str) or not doc.strip() or "\n" in doc:
        raise bad("has no one-line doc")
    flags = {f: spec.get(f, False) for f in ("repeatable", "optional_value", "variadic",
                                             "owned", "posture", "hidden")}
    for f, value in flags.items():
        if not isinstance(value, bool):
            raise bad(f"has {f} {value!r}, not a bool")
    retired = None

    values = spec.get("values")
    if values is not None:
        if (kind not in ("enum", "string") or not _str_list(values) or not values
                or len(set(values)) != len(values)):
            raise bad("has values, which only an enum or a string row takes, as a list "
                      "of distinct strings")
        values = tuple(values)
    elif kind == "enum":
        raise bad("is an enum without values")

    env = spec.get("env")
    if env is not None:
        prefix = names.env_prefix(MODULE)
        if (not isinstance(env, str) or not env.startswith(prefix) or env == prefix
                or not re.fullmatch(r"[A-Z0-9_]+", env)):
            raise bad(f"has env {env!r}; name one upper-case variable starting {prefix}")
        if kind == "list":
            raise bad("has env on a list")

    items = spec.get("items")
    if items is not None and (kind != "list" or items not in ("path", "setting")):
        raise bad("has items, which only a list row takes, as \"path\" or \"setting\"")
    config_path = spec.get("config_path")
    if config_path is not None:
        if harness == LAUNCHER:
            raise bad("has config_path, which only a harness row takes")
        if composer == PLAIN:
            raise bad("has config_path, which a harness with no composer of its own "
                      "does not take")
        parts = config_path.split(".") if isinstance(config_path, str) else []
        if (not parts or any(part not in ("<agent>", "<item>")
                             and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", part)
                             for part in parts)):
            raise bad(f"has config_path {config_path!r}, which is not a dotted path "
                      "of names, <agent> or <item>")
    if (flags["repeatable"] or flags["variadic"]) and kind != "list":
        raise bad("is repeatable or variadic but not a list")

    flag = spec.get("flag")
    aliases = spec.get("aliases", [])
    raw_modes = spec.get("modes")
    if harness == LAUNCHER:
        for f in ("flag", "aliases", "modes", "optional_value", "since", "hidden"):
            if spec.get(f):
                raise bad(f"is a launcher row, which takes no {f}")
        modes = MappingProxyType({})
    else:
        if flag is not None and not (isinstance(flag, str) and _FLAG.fullmatch(flag)):
            raise bad(f"has flag {flag!r}, which is not a flag")
        if not _str_list(aliases) or not all(_FLAG.fullmatch(a) for a in aliases):
            raise bad("has aliases that are not a list of flags")
        if aliases and flag is None:
            raise bad("has aliases but no flag")
        modes = _modes(raw_modes, flag, harness, mode_names, bad,
                       allow_empty=config_path is not None or flags["owned"])
    if flags["optional_value"]:
        if kind != "string" or default is not False:
            raise bad("takes an optional value, so it is a string row whose default is "
                      "false")
    since = spec.get("since")
    if since is not None and not (isinstance(since, str) and _VERSION.fullmatch(since)):
        raise bad(f"has since {since!r}, which is not a version")
    requires = _requires(spec.get("requires"), bad)
    condition = _condition(spec.get("condition"), bad)
    when = _when(spec.get("when"), kind, values, bad)
    retired_values = _retired_values(spec.get("retired_values"), kind, values, bad)
    offered_with = spec.get("offered_with")
    if offered_with is not None:
        if harness != LAUNCHER or not (isinstance(offered_with, str)
                                       and _NAME.fullmatch(offered_with)):
            raise bad("has offered_with, which only a launcher row takes, naming another "
                      "launcher row")
        if offered_with == name:
            raise bad("is offered_with itself")
    if flags["owned"] and flags["posture"]:
        raise bad("is both owned and a posture row")
    fork = spec.get("fork")
    panel = _panel(spec, kind, values, bad, name, harness)
    look_up = spec.get("look_up")
    if look_up is not None and (not isinstance(look_up, str) or not look_up.strip()
                                or "\n" in look_up):
        raise bad(f"has look_up {look_up!r}, which is not one line of a command")
    unset_value = spec.get("unset")
    if unset_value is not None and kind not in ("int", "float", "bool"):
        raise bad("has unset, which only an int, a float or a bool row takes")

    built = Row(name=name, harness=None if harness == LAUNCHER else harness, type=kind,
                default=default, doc=doc, values=values, env=env, retired=retired,
                flag=flag, aliases=tuple(aliases), modes=modes, items=items,
                config_path=config_path,
                since=since, requires=requires, condition=condition,
                when=MappingProxyType(when), retired_values=retired_values,
                offered_with=offered_with, fork=fork, unset=unset_value, look_up=look_up,
                **panel, **flags)
    if unset_value is not None:
        try:
            built.check(unset_value)
        except BadValue as exc:
            raise bad(f"has an unset value that does not fit: {exc.problem}") from None
    if retired is None:
        try:
            checked = (built.check(default)
                       if not (kind in ("path", "float") and default == "") else None)
        except BadValue as exc:
            raise bad(f"has a default that does not fit: {exc.problem}") from None
        if kind == "enum" and default != "" and checked not in values:
            raise bad("has a default outside its values")
    if fork not in FORK_CLASSES:
        raise bad(f"has no fork class; class it {', '.join(FORK_CLASSES)}" if fork is None
                  else f"has fork {fork!r}; class it {', '.join(FORK_CLASSES)}")
    return built


def _retired_row(name, spec, harness, bad) -> Row:
    """A retired row: `retired` alone, the words of what to do instead. Its type is
    `string` and its fork class `drop`, which nothing reads: every reader refuses or
    drops it first."""
    retired = spec["retired"]
    if not isinstance(retired, str) or not retired.strip():
        raise bad("has an empty retired; say what to do instead")
    others = sorted(set(spec) - {"retired"})
    if others:
        raise bad(f"is retired, so it takes no {', '.join(others)}")
    return Row(name=name, harness=None if harness == LAUNCHER else harness, type="string",
               default="", doc=retired, retired=retired, fork="drop")


def _retired_values(raw, kind, values, bad) -> Mapping[str, str]:
    """An `enum` row's `retired_values`: each a value the row no longer takes, and the
    words of what to do instead."""
    if raw is None:
        return MappingProxyType({})
    if kind != "enum":
        raise bad("has retired_values, which only an enum row takes")
    if not isinstance(raw, dict) or not raw or not all(
            isinstance(v, str) and v.strip() for v in raw.values()):
        raise bad("has retired_values that are not a table of value to what to do instead")
    taken = sorted(set(raw) & set(values or ()))
    if taken:
        raise bad(f"retires {', '.join(taken)}, which its values still take")
    return MappingProxyType(dict(raw))


def _requires(raw, bad, what: str = "requires") -> str | tuple[str, ...] | None:
    """A row's (or a value's) `requires`, or a row's `shown_with`, named by `what`: one
    module's name, or a list of distinct ones."""
    if raw is None:
        return None
    if isinstance(raw, str):
        if not names.is_module_name(raw):
            raise bad(f"has {what} {raw!r}, which is not a module name")
        return raw
    if (not _str_list(raw) or not raw or len(set(raw)) != len(raw)
            or not all(names.is_module_name(m) for m in raw)):
        raise bad(f"has {what} {raw!r}, which is not a module name or a list of distinct "
                  "module names")
    return raw[0] if len(raw) == 1 else tuple(raw)


def _panel(spec, kind, values, bad, name: str = "", harness: str = LAUNCHER) -> dict:
    """A row's `PANEL_FIELDS`, checked, as `Row` holds them."""
    group, sub = spec.get("group"), spec.get("sub")
    if group is not None and group not in GROUPS:
        raise bad(f"has group {group!r}; the groups are {', '.join(GROUPS)}")
    for f in ("sub", "label"):
        text = spec.get(f)
        if text is not None and (not isinstance(text, str) or not text.strip()
                                 or "\n" in text):
            raise bad(f"has {f} {text!r}, which is not one line of words")
    if sub is not None and group is None:
        raise bad("has a sub but no group")
    danger = spec.get("danger", [])
    if not _str_list(danger) or len(set(danger)) != len(danger) or (
            "danger" in spec and not danger):
        raise bad(f"has danger {danger!r}, which is not a list of distinct strings")
    if kind not in ("enum", "string"):
        if danger:
            raise bad("has danger, which only an enum or a string row takes")
    elif values is not None and set(danger) - set(values):
        raise bad(f"has danger {danger!r}, which names a value outside its values")
    asks = _asks_less(spec, name, harness, kind, values, danger, bad)
    carry = spec.get("carry", True)
    if not isinstance(carry, bool):
        raise bad(f"has carry {carry!r}, not a bool")
    shown_with = _requires(spec.get("shown_with"), bad, "shown_with")
    typed_with = spec.get("typed_with")
    if typed_with is not None:
        if not isinstance(typed_with, str) or not names.is_module_name(typed_with):
            raise bad(f"has typed_with {typed_with!r}, which is not a module name")
        if kind != "string" or values is None:
            raise bad("has typed_with, which only a string row with values takes")
    return {"group": group, "sub": sub, "label": spec.get("label"),
            "danger": tuple(danger), "asks_less": asks, "carry": carry,
            "shown_with": () if shown_with is None else
            (shown_with,) if isinstance(shown_with, str) else shown_with,
            "typed_with": typed_with}


def _asks_less(spec, name, harness, kind, values, danger, bad) -> tuple[str, ...] | None:
    """A row's `asks_less`, checked: distinct strings, `*` alone, for an `enum` or a
    `bool` row only its values besides the marks that are no value; `<entries>` only on a
    row `BY_ENTRY_ROWS` names, `<adds-to-defaults>` only on a list and
    `<drops-defaults>` on no bool or path. Every `danger` value is among them. None when
    the row has none: it reads as `*`."""
    if "asks_less" not in spec:
        return None
    marks = spec["asks_less"]
    if not _str_list(marks) or len(set(marks)) != len(marks) or not all(marks):
        raise bad(f"has asks_less {marks!r}, which is not a list of distinct strings")
    if ANY_VALUE in marks and len(marks) > 1:
        raise bad("has asks_less with * and more: * is any value")
    if BY_ENTRY in marks:
        harnesses = BY_ENTRY_ROWS.get(name, ())
        if name not in BY_ENTRY_ROWS or (harnesses is not None and harness not in harnesses):
            raise bad(f"has asks_less {BY_ENTRY}, which only {', '.join(BY_ENTRY_ROWS)} "
                      "rows take where a function judges them")
    if DROPS_DEFAULTS in marks and kind in ("bool", "path"):
        raise bad(f"has asks_less {DROPS_DEFAULTS}, which a bool or a path row doesn't take: "
                  "name the value")
    if ADDS_TO_DEFAULTS in marks and kind != "list":
        raise bad(f"has asks_less {ADDS_TO_DEFAULTS}, which only a list row takes")
    if START_DIR in marks and (harness != LAUNCHER or name not in START_DIR_ROWS):
        raise bad(f"has asks_less {START_DIR}, which only the launcher's "
                  f"{', '.join(START_DIR_ROWS)} rows take")
    named = set(marks) - {ANY_VALUE, DROPS_DEFAULTS, ADDS_TO_DEFAULTS, BY_ENTRY, START_DIR}
    closed = ("true", "false") if kind == "bool" else values if kind == "enum" else None
    if closed is not None and named - set(closed):
        raise bad(f"has asks_less {sorted(named - set(closed))!r}, which names a value "
                  "outside its values")
    if ANY_VALUE not in marks and set(danger) - set(marks):
        raise bad(f"has danger {sorted(set(danger) - set(marks))!r}, which its asks_less "
                  "does not hold")
    return tuple(marks)


def _condition(raw, bad) -> str | None:
    if raw is not None and raw not in CONDITIONS:
        raise bad(f"has condition {raw!r}; the conditions are {', '.join(CONDITIONS)}")
    return raw


def _when(raw, kind, values, bad) -> dict[str, When]:
    """An `enum` row's `when`: per value it names, that value's needs and words."""
    if raw is None:
        return {}
    if kind != "enum" or not isinstance(raw, dict) or not raw:
        raise bad("has when, which only an enum row takes, as a table of its values")
    out = {}
    for value, spec in raw.items():
        if value not in values:
            raise bad(f"has when for {value!r}, which is not one of its values")
        if not isinstance(spec, dict) or set(spec) - set(WHEN_FIELDS):
            raise bad(f"has when.{value}, which takes only {', '.join(WHEN_FIELDS)}")
        refused, hint = spec.get("refused"), spec.get("hint")
        if not (isinstance(refused, str) and refused.strip()
                and isinstance(hint, str) and hint.strip()):
            raise bad(f"has when.{value} without the words it is refused with (refused "
                      "and hint)")
        target = spec.get("target")
        if target is not None and not isinstance(target, str):
            raise bad(f"has when.{value} target {target!r}, which is not a target's name")
        needs = _requires(spec.get("requires"), bad)
        out[value] = When(requires=() if needs is None else
                          ((needs,) if isinstance(needs, str) else needs),
                          condition=_condition(spec.get("condition"), bad),
                          target=target, refused=refused, hint=hint)
    return out


def _modes(raw, flag, harness, mode_names, bad, *, allow_empty: bool = False
           ) -> Mapping[str, Spelling]:
    if raw is None:
        raise bad("has no modes; a harness row names the commands it composes into")
    out: dict[str, Spelling] = {}
    if isinstance(raw, list):
        if not _str_list(raw) or not raw:
            raise bad("has modes that are not a list of mode names")
        if flag is None and not allow_empty:
            raise bad("lists its modes by name but has no flag for them to take")
        raw = {mode: flag or "" for mode in raw}
    if not isinstance(raw, dict) or not raw:
        raise bad("has modes that are neither a list of names nor a table of spellings")
    for mode, spelling in raw.items():
        if mode not in mode_names:
            raise bad(f"names mode {mode!r}; {harness}'s modes are "
                      f"{', '.join(mode_names)}")
        if isinstance(spelling, str):
            spelling = {"flag": spelling}
        if not isinstance(spelling, dict) or set(spelling) - set(SPELLING_FIELDS):
            raise bad(f"spells mode {mode} with something other than a flag or a table "
                      f"of {', '.join(SPELLING_FIELDS)}")
        f, value, join = spelling.get("flag"), spelling.get("value"), spelling.get("join")
        if not (isinstance(f, str) and (_FLAG.fullmatch(f) or f == "")):
            raise bad(f"spells mode {mode} with {f!r}, which is not a flag")
        if value is not None and (not isinstance(value, str) or not value):
            raise bad(f"spells mode {mode} with a value template that is not a string")
        if join is not None and not isinstance(join, str):
            raise bad(f"spells mode {mode} with a join that is not a string")
        out[mode] = Spelling(f, value, join)
    return MappingProxyType(out)


# -- the modes rule -------------------------------------------------------------------

@dataclass(frozen=True)
class Fit:
    """What one mode composes of a launch's values. `applied` holds the harness rows the
    mode takes, by name, set values only; `not_applied` the rows set by a default that
    the mode does not take, which the launch records as not applied."""

    mode: str
    applied: Mapping[str, object]
    not_applied: tuple[str, ...]


def fit(harness: str, mode: str, values: Mapping[str, object],
        chosen: Iterable[str] = ()) -> Fit:
    """Apply the modes rule to a launch's resolved `values`.

    `chosen` names the rows whose value was chosen for this launch, typed or from the
    named preset; the others came from a default (the shipped one or `[defaults]`). A
    harness row whose `modes` lacks `mode` is not composed: when it was chosen,
    `NotTaken` is raised naming the row and the mode; when it is a default, it is left
    out and named in `not_applied`. Launcher rows are not the composer's flags and are
    left to the caller. An owned harness row that shares a launcher row's name (Codex's
    `cwd`) takes that row's value.
    """
    if mode not in MODES.get(harness, ()):
        raise ValueError(f"{harness} has no mode {mode!r}")
    chosen = frozenset(chosen)
    catalog = load(harness)
    applied: dict[str, object] = {}
    not_applied: list[str] = []
    for row_ in catalog:
        if row_.name not in values or not row_.sets(values[row_.name]):
            continue
        if mode in row_.modes:
            applied[row_.name] = values[row_.name]
        elif row_.name in chosen:
            raise NotTaken(row_.name, harness, mode)
        else:
            not_applied.append(row_.name)
    return Fit(mode, MappingProxyType(applied), tuple(not_applied))


def refuse_values(harness: str, values: Mapping[str, object], *,
                  chosen: Iterable[str] = (),
                  available: Callable[[str], bool] | None = None) -> None:
    """Refuse a launch's resolved `values` where one breaks a rule between rows, with
    the rule's own words (`NeedsModule`):

    - a value whose `when` needs are not met: a module absent, its condition not
      holding here, or the launch's `target` another;
    - a row chosen for this launch (`chosen`: typed or from the preset) whose
      `offered_with` row is at its default, which leaves it nothing to do.

    A row not in `values` is not offered here and is not looked at. First come
    `refuse_scratch_recycle`, `refuse_warn_mark`, `refuse_stop_mark`,
    `refuse_hand_in_root` and `start_text.refuse`, so a launch, its preview,
    `presets check` and a preset's save all refuse those in their own words. Run limits
    are checked
    here too, so a preset and a typed launch reject the same negative or unsupported
    value."""
    refuse_scratch_recycle(values)
    refuse_compact_recycle(values)
    refuse_warn_mark(values)
    refuse_stop_mark(values)
    refuse_hand_in_root(values)
    from . import run_limit, start_text

    start_text.refuse(values)
    run_limit.refuse(harness, values)
    avail = _available(available)
    chosen = frozenset(chosen)
    for name, value in values.items():
        row_ = row(harness, name)
        if row_ is None:
            continue
        need = row_.when.get(value) if isinstance(value, str) else None
        if need is not None and not _met(need, values, avail, harness):
            raise NeedsModule(row_, need.refused, need.hint)
        if row_.offered_with is not None and name in chosen:
            other = row(harness, row_.offered_with)
            if other is None or values.get(other.name, other.default) in (None, "",
                                                                            other.default):
                raise NeedsModule(row_, f"{name} needs {row_.offered_with}",
                                  f"set {row_.offered_with} too, or leave {name} out")


#: Why a scratch launch may not recycle itself, and what to do instead: a scratch folder
#: has no notes directory to keep a handoff in.
SCRATCH_RECYCLE = ("a scratch launch can't recycle itself",
                   "set recycle_at_limit off, or launch in a directory")


class ScratchRecycle(Refused):
    """A scratch launch set to recycle itself (`recycle_at_limit = relaunch`): a scratch
    folder has no notes directory to keep its handoff in."""

    code = "scratch-recycle"


def refuse_scratch_recycle(values: Mapping[str, object]) -> None:
    """Refuse `ScratchRecycle` when `values` set `scratch` and `recycle_at_limit =
    relaunch` together. `presets.resolve` has already set a `[defaults]` relaunch to
    `off` on a scratch launch, so what reaches here was typed or set by the preset."""
    if bool(values.get("scratch")) and values.get("recycle_at_limit") == "relaunch":
        raise ScratchRecycle("recycle_at_limit", *SCRATCH_RECYCLE)


class CompactionOff(Refused):
    """A launch set to compact on cache expiry while automatic compaction is off."""

    code = "compaction-off"


def refuse_compact_recycle(values: Mapping[str, object]) -> None:
    """Refuse cache-expiry compaction while `compaction.enabled` is off."""
    if values.get("recycle_on_expiry") != "compact":
        return
    from . import settings

    if settings.current()["compaction.enabled"] is False:
        raise CompactionOff(
            "recycle_on_expiry",
            "recycle_on_expiry compact needs compaction.enabled",
            "set compaction.enabled true, use recycle_on_expiry clear, or leave it off")


class StopMark(Refused):
    """A `stop_at` a launch can't take: not a multiple `<k>x`, on a launch that warns at
    no mark or at a percent of the context window, not past its `warn_at` mark, or on a
    launch whose session can't relaunch itself, the stop's one way out
    (`presets.resolve` refuses that last)."""

    code = "stop-mark"


class WarnMark(Refused):
    """A set `warn_at` that is neither `off` nor a warning mark (`selfrecycle.is_mark`)."""

    code = "warn-mark"


#: The row holding the mark past which a session may only wrap up.
STOP_AT = "stop_at"
#: usage's interface that has the stop: its stamps' names and `cost_multiple`.
STOP_USAGE_INTERFACE = 3
#: The row that switches on Tracker for a launch.
TRACKER_ACCESS = "tracker_access"
#: The name Tracker publishes in its announcement, even when Tracker has no API.
TRACKER_ACCESS_ENV = "MOXI_TRACKER_ACCESS"  # noqa: MX2 -- match Tracker's published stamp
#: The row naming which usage commands a launched agent may run: off, own or all.
USAGE_CLI = "usage_cli"
#: usage's interface that has `CLI_ENV`, the name a launch stamps `usage_cli` under.
CLI_USAGE_INTERFACE = 16
#: usage's interface that has `is_mark`: a warning mark is a named mark or a percent of
#: the context window.
MARK_USAGE_INTERFACE = 20
#: usage's interface that has the safety limit on context: `SAFETY_AT_ENV`, the name a
#: launch stamps it under, `safety_limit_percent` and `session_safety`.
SAFETY_USAGE_INTERFACE = 21
#: The hint of a `warn_at` that names no mark, where usage takes a percent.
WARN_MARK_HINT = ("set it to 1x, 1.5x or 2x, to a whole percent of the context window "
                  "from 1% to 90% such as 30%, or to off")
#: The hint of a `stop_at` on a launch that warns at no mark.
STOP_WARN_HINT = "set warn_at first (1x, 1.5x or 2x), then a stop_at past it"
#: The hint of a `stop_at` that is not a multiple `<k>x`.
STOP_FORM_HINT = ("set it to a multiple <k>x past warn_at, k a number of at most two "
                  "decimal places and at least 1, such as 2.5x or 3x")


def refuse_stop_mark(values: Mapping[str, object]) -> None:
    """Refuse `StopMark` when `values` set a `stop_at` that is not a multiple `<k>x` (by
    usage's `cost_multiple`), or set one on a launch whose `warn_at` is not one of the
    named marks (with the hint to set `warn_at` first, so the warning always comes
    before the stop), or whose k is not above `warn_at`'s, naming that mark. Where
    `warn_at` is no named mark, a value that is no mark at all meets `refuse_warn_mark`
    first; a percent of the context window is refused in words of its own, since which
    of the two comes first isn't known before the session runs. A usage without the
    stop (`STOP_USAGE_INTERFACE`) refuses any `stop_at`."""
    stop = values.get(STOP_AT)
    if not is_set(stop):
        return
    from moxi import modules

    from . import selfrecycle

    found = modules.load("usage", interface=STOP_USAGE_INTERFACE)
    if not found.ok or found.api is None:
        raise StopMark(STOP_AT, "stop_at needs usage's stop, which the usage here lacks",
                       f"upgrade {names.distribution('usage')}, or leave stop_at out")
    k = found.api.cost_multiple(stop)
    if k is None:
        raise StopMark(STOP_AT, f"stop_at cannot be {stop!r}", STOP_FORM_HINT)
    warn = values.get(selfrecycle.WARN_AT)
    if warn not in selfrecycle.MARKS:
        refuse_warn_mark(values)
        if selfrecycle.is_mark(warn):
            raise StopMark(STOP_AT, f"stop_at needs a warn_at multiple before it, and "
                                    f"warn_at {warn} is a percent of the context window: "
                                    "which comes first isn't known before the session runs",
                           STOP_WARN_HINT)
        raise StopMark(STOP_AT, f"stop_at needs a warn_at mark before it, and this launch "
                                f"warns at none (warn_at {warn or 'unset'})", STOP_WARN_HINT)
    below = found.api.cost_multiple(warn)
    if k <= below:
        raise StopMark(STOP_AT, f"stop_at {stop} is not past warn_at {warn}",
                       f"set stop_at past {warn}, such as {below + 0.5:g}x")


def refuse_warn_mark(values: Mapping[str, object]) -> None:
    """Refuse `WarnMark` when `values` set a `warn_at` (`is_set`) that is neither `off`
    nor a warning mark (`selfrecycle.is_mark`), the text as it is written: no trimming.
    The hint offers a percent only where the usage here takes one
    (`MARK_USAGE_INTERFACE`)."""
    from . import selfrecycle

    warn = values.get(selfrecycle.WARN_AT)
    if not is_set(warn) or warn == "off" or selfrecycle.is_mark(warn):
        return
    from moxi import modules

    found = modules.load("usage", interface=MARK_USAGE_INTERFACE)
    hint = WARN_MARK_HINT if found.ok and found.api is not None else (
        "set it to 1x, 1.5x, 2x or off; a percent of the context window needs a newer "
        f"usage: upgrade {names.distribution('usage')}")
    raise WarnMark(selfrecycle.WARN_AT, f"warn_at cannot be {warn!r}", hint)


class HandInRoot(Refused):
    """A `hand_in_root` that names no existing folder."""

    code = "no-hand-in-root"


#: The row naming the extra folder a stopped session may write its notes in.
HAND_IN_ROOT = "hand_in_root"
#: usage's interface that names that folder's stamp.
STOP_ROOT_USAGE_INTERFACE = 11
#: The row that latches the stop at the first commit past the warn mark.
STOP_AT_COMMIT = "stop_at_commit"
#: usage's interface that names that switch's stamp.
STOP_AT_COMMIT_USAGE_INTERFACE = 13


def refuse_hand_in_root(values: Mapping[str, object]) -> None:
    """Refuse `HandInRoot` when `values` set a `hand_in_root` that is not an existing
    folder."""
    root = values.get(HAND_IN_ROOT)
    if is_set(root) and not os.path.isdir(str(root)):
        raise HandInRoot(HAND_IN_ROOT, f"hand_in_root {root} is not an existing folder",
                         "name a folder that exists, or leave hand_in_root out")


def _met(need: When, values: Mapping[str, object], avail: Callable[[str], bool],
         harness: str | None) -> bool:
    if not all(avail(module) for module in need.requires):
        return False
    if need.target is not None and values.get("target") != need.target:
        return False
    return need.condition is None or CONDITIONS[need.condition](harness) is None


# -- conditions -----------------------------------------------------------------------

def slots_here() -> bool:
    """Whether slots run here: slots is installed and its `supported()` says so."""
    from . import slots

    api = slots.api()
    if api is None:
        return False
    try:
        return bool(api.supported().ok)
    except Exception:  # noqa: BLE001  (slots that can't say runs nothing here)
        return False


def cache_timed() -> tuple[str, ...]:
    """The harnesses whose sessions cache's timer asks about: cache's own
    `TIMED_HARNESSES`, then its `TIMED_HEADLESS_HARNESSES` (those it times whose rows a
    launcher may offer only where it refuses them on a launch with a window, as this one
    does), else `CACHE_TIMED` when cache is absent, does not load or does not publish the
    first name. A cache without the second name adds nothing."""
    from moxi import modules

    try:
        found = modules.load("cache", interface=1)
    except Exception:  # noqa: BLE001  (a cache that can't say times what an older one does)
        return CACHE_TIMED
    named = _names(getattr(found.api, "TIMED_HARNESSES", None) if found.ok else None)
    if named is None:
        return CACHE_TIMED
    headless = _names(getattr(found.api, "TIMED_HEADLESS_HARNESSES", None)) or ()
    return named + tuple(h for h in headless if h not in named)


def _names(given: object) -> tuple[str, ...] | None:
    """`given` as a tuple of harness names, or None when it is not a list of strings."""
    if isinstance(given, (tuple, list)) and all(isinstance(h, str) for h in given):
        return tuple(given)
    return None


def _cache_timer(harness: str | None) -> str | None:
    """Words for why cache's timer can't ask about a launch's session, or None when it
    can: it times only the harnesses `cache_timed` names. Its asks read no session's
    environment (the job decides from the launch log), so the condition is the same on
    every system."""
    if harness is None:
        return None
    timed = cache_timed()
    if harness not in timed:
        return (f"needs cache to time {harness} sessions, and cache times only "
                f"{', '.join(timed)} sessions")
    return None


def _slots_here(harness: str | None) -> str | None:
    return None if slots_here() else "needs slots, which can't run here"


#: usage's interface that publishes `STATE_HOME_ENV`, the usage state-home variable.
USAGE_STATE_HOME_INTERFACE = 7


def usage_state_home_env() -> str | None:
    """The environment variable name usage publishes for its state root (interface 7),
    or None when usage lacks that interface or does not publish a non-empty name."""
    from moxi import modules

    found = modules.load("usage", interface=USAGE_STATE_HOME_INTERFACE)
    if not found.ok or found.api is None:
        return None
    name = getattr(found.api, "STATE_HOME_ENV", None)
    return name if isinstance(name, str) and name else None


def _profile_dir(harness: str | None) -> str | None:
    """Why `harness` cannot take a private profile directory, or None when its core row
    publishes the environment name that moves its own directory. With no harness named,
    the general catalog offers the row; the selected harness checks it at resolution."""
    from moxi import harnesses

    if harness is None:
        return None
    facts = harnesses.built_in().get(str(harness))
    if facts is not None and facts.own_dir_env:
        return None
    return f"needs {harness} to publish a profile variable"


def _usage_state_home(harness: str | None) -> str | None:
    """Why `usage_state_home` cannot be offered here, or None when usage publishes its
    state-home variable (interface 7)."""
    del harness
    if usage_state_home_env() is not None:
        return None
    return "needs a newer usage that publishes its state-home variable"


def _memory_snapshot(harness: str | None) -> str | None:
    """Why `memory_snapshot` cannot be offered here, or None when memory publishes its
    memory snapshot seat (`memory_seat.condition`)."""
    from . import memory_seat

    return memory_seat.condition(harness)


def _memory_snapshot_sandboxed(harness: str | None) -> str | None:
    """Why `memory_snapshot_sandboxed` cannot be offered here, or None when memory
    publishes its sandbox calls (`memory_seat.sandbox_condition`)."""
    from . import memory_seat

    return memory_seat.sandbox_condition(harness)


#: The conditions a row or a value may name, each giving the words for why it does not
#: hold (after the row's name), or None when it holds.
CONDITIONS: Mapping[str, Callable[[str | None], str | None]] = MappingProxyType({
    "cache-timer": lambda harness: _cache_timer(harness),
    "memory-snapshot": lambda harness: _memory_snapshot(harness),
    "memory-snapshot-sandboxed": lambda harness: _memory_snapshot_sandboxed(harness),
    "profile-dir": lambda harness: _profile_dir(harness),
    "slots-here": lambda harness: _slots_here(harness),
    "usage-state-home": lambda harness: _usage_state_home(harness),
})


# -- the parser -----------------------------------------------------------------------

class _Parser(argparse.ArgumentParser):
    """A parser that raises `BadValue` instead of exiting."""

    def error(self, message):
        raise BadValue(None, message, "see moxi launcher catalog for the flags a launch "
                                      "takes")


class _Retired(argparse.Action):
    def __init__(self, *args, retired: str = "", **kwargs):
        self.retired = retired
        super().__init__(*args, nargs=0, **kwargs)

    def __call__(self, parser, namespace, values, option_string=None):
        raise Retired(self.dest, f"{option_string} is retired", self.retired)


def build_parser(harness: str, *, available: Callable[[str], bool] | None = None,
                 prog: str = "moxi launcher run") -> argparse.ArgumentParser:
    """The parser of a `harness` launch's flags: one option per row offered on this
    install on some launch target of the harness (`Row.taken_on`), the launcher's rows
    first, since a preset or `[defaults]` may set the target after the flags are read;
    the resolver refuses a row the launch's own target doesn't take, except
    `comms_tools`, which is parsed on every install and left out when unavailable.
    The parser has no `--help` of its own, abbreviates nothing, and leaves every
    option None unless typed."""
    parser = _Parser(prog=prog, add_help=False, allow_abbrev=False)
    avail = _available(available)
    rows = [*launcher(), *load(harness)]
    taken: set = set()
    for row_ in rows:
        if row_.option in taken or row_.name == EXTRA or row_.owned:
            continue
        if row_.retired is not None:
            parser.add_argument(row_.option, dest=row_.name, action=_Retired,
                                retired=row_.retired, help=argparse.SUPPRESS)
            taken.add(row_.option)
            continue
        if row_.name != COMMS_TOOLS and not row_.taken_on(avail, harness):
            continue
        taken.add(row_.option)
        _add_option(parser, row_)
    return parser


def _add_option(parser: argparse.ArgumentParser, row_: Row) -> None:
    # argparse reads a help text as a format: a bare percent sign in it fails, on some
    # Python versions as soon as the option is added.
    common = {"dest": row_.name, "default": None, "help": row_.doc.replace("%", "%%")}
    if row_.type == "bool":
        parser.add_argument(row_.option, action=argparse.BooleanOptionalAction, **common)
    elif row_.optional_value:
        parser.add_argument(row_.option, nargs="?", const=True, metavar="VALUE", **common)
    elif row_.type == "list":
        convert = cli_path if row_.items == "path" else str
        if row_.variadic:
            parser.add_argument(row_.option, nargs="+", action="extend", type=convert,
                                metavar="VALUE", **common)
        else:
            parser.add_argument(row_.option, action="append", type=convert,
                                metavar="VALUE", **common)
    else:
        convert = {"int": int, "float": float, "path": cli_path}.get(row_.type, str)
        # A retired value passes the parser, so `Row.check` refuses it with its hint.
        choices = (*row_.values, *row_.retired_values) if row_.type == "enum" else None
        parser.add_argument(row_.option, type=convert, choices=choices,
                            metavar=row_.name.upper(), **common)


@dataclass(frozen=True)
class Parsed:
    """A launch's typed flags. `values` holds the rows typed, checked, by name;
    `unknown` the flags the parser did not know, in order, `tail` the words after `--`,
    and `extra` the unknown flags then the tail, which go last on the harness's argv."""

    harness: str
    values: Mapping[str, object]
    unknown: tuple[str, ...]
    extra: tuple[str, ...]
    tail: tuple[str, ...] = ()

    @property
    def warning(self) -> str | None:
        """The one warning line for the unknown flags, or None."""
        if not self.unknown:
            return None
        return ("passing on, last on the argv, flags the catalog does not know: "
                + " ".join(self.unknown))


def parse(argv: Sequence[str], harness: str, *,
          available: Callable[[str], bool] | None = None,
          off_posture: bool = False,
          source: str = "the API") -> Parsed:
    """Read a launch's flags for `harness`. Words after the first `--` are passed on as
    given; unknown flags before it are passed on too, after one warning. A passed-on flag
    that spells an owned or a posture row raises `Owned`; a flag of a row this install
    offers on no launch target of the harness raises `NeedsModule`; a bad value raises
    `BadValue`. A typed relative
    path is read against this process's directory."""
    argv = list(argv)
    tail: list[str] = []
    if "--" in argv:
        cut = argv.index("--")
        argv, tail = argv[:cut], argv[cut + 1:]
    avail = _available(available)
    parser = build_parser(harness, available=avail)
    namespace, unknown = parser.parse_known_args(argv)
    _refuse_unoffered(harness, unknown, avail)
    values = {}
    for name, value in vars(namespace).items():
        if value is None:
            continue
        found = row(harness, name)
        values[name] = found.check(value) if found is not None else value
        if name == "settings" and settings_text(str(values[name])):
            typed = read_settings(harness, {name: values[name]}, cwd=None)
            if typed is not None:
                typed.refuse(harness, off_posture=True, source=source)
    extra = [*unknown, *tail]
    refuse_passthrough(harness, extra, prompt_words=False, off_posture=off_posture,
                       source=source)
    return Parsed(harness, MappingProxyType(values), tuple(unknown), tuple(extra),
                  tuple(tail))


def typed_harness(argv: Sequence[str]) -> str | None:
    """The harness `argv` names with `--harness`, before any `--`, or None. A caller
    needs it to pick the catalog before parsing the rest."""
    argv = list(argv)
    if "--" in argv:
        argv = argv[:argv.index("--")]
    peek = _Parser(add_help=False, allow_abbrev=False)
    peek.add_argument("--harness", choices=HARNESSES)
    namespace, _ = peek.parse_known_args(argv)
    return namespace.harness


def _unreasoned(harness: str) -> set[str]:
    """The flags of `PASSTHROUGH_FLAG_CLASSES` with no reason on record to pass on: in no
    set of `PASSTHROUGH_REASONS`, in no row, and not refused or classed elsewhere."""
    table = PASSTHROUGH_FLAG_CLASSES.get(harness, {})
    placed = set().union(*PASSTHROUGH_REASONS.get(harness, {}).values(),
                         POSTURE_FLAGS.get(harness, ()), HELD_FLAGS.get(harness, ()),
                         UNJUDGED_FLAGS.get(harness, ()))
    left = {flag for flag, class_ in table.items()
            if class_ != "prompt" and flag not in placed}
    if left:
        for row_ in load(harness):
            left -= {row_.flag, *row_.aliases, *(one.flag for one in row_.modes.values())}
    return left


def unjudged_passed_words(harness: str, tokens: Sequence[str], *,
                          settings: Settings | None = None) -> tuple[tuple[str, str], ...]:
    """Every passed-on word of `tokens` the launcher cannot judge, as (word,
    reason) pairs in the order they stand: a flag in `UNJUDGED_FLAGS`, a flag the
    table does not hold standing alone, and each settings key it cannot judge
    (`settings` as in `refuse_passthrough`).
    A word known to set what a posture row sets is not one of these."""
    tokens = [str(token) for token in tokens]
    unjudged_flags = UNJUDGED_FLAGS.get(harness, set()) | _unreasoned(harness)
    found: list[tuple[str, str]] = []
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token == "--":
            break
        flag, attached = _split_passed_flag(harness, token)
        if flag is None:
            i += 1
            continue
        value = attached if attached is not None else (
            tokens[i + 1] if i + 1 < len(tokens) else None)
        if flag == SETTINGS_FLAG and value is not None:
            passed = _passed_settings(harness, value, settings)
            found += passed.pairs if passed is not None else ()
        elif flag in unjudged_flags:
            found.append((flag, "unknown to Moxi"))
        elif _passthrough_flag_class(harness, flag) is None:
            # Standing alone only: with a value the walk refuses it as unclear.
            following = tokens[i + 1] if i + 1 < len(tokens) else None
            if attached is None and (following is None or following == "--"
                                     or _split_passed_flag(harness, following)[0]
                                     is not None):
                found.append((flag, "unknown to Moxi"))
        i += 1
    return tuple(found)


def refuse_passthrough(harness: str, tokens: Sequence[str], mode: str | None = None, *,
                       source: str = "the API", rewritten: str | None = None,
                       prompt_words: bool = True, off_posture: bool = False,
                       unjudged: list | None = None,
                       settings: Settings | None = None) -> None:
    """Raise `Owned` when a token of `tokens`, flags passed on to `harness`, spells an
    owned or a posture row in any of its modes, `PostureFlag` when it is a flag with
    no row that sets what a posture row sets (`POSTURE_FLAGS`), `HeldFlag` when it is a
    flag no launch passes on (`HELD_FLAGS`), `HeldValue` when a token is a held
    value of a flag or a config override with a held key (`HELD_VALUES`, `HELD_KEYS`),
    and `PostureKey` when it is a config override or a settings string whose key does
    (`POSTURE_KEYS`, `POSTURE_SETTINGS`). A templated spelling (Codex's `-c
    check_for_update_on_startup=false`) matches only when the value's key does. For
    OpenCode, every key yargs derives from an argument is compared: aliases, short
    groups, negation, dotted keys, and camelCase or kebab-case expansion. A form that
    cannot be classified safely raises `UnclassifiedFlag`. `mode` is the launch's mode
    when it is known, for the refusal's hint; a mode that reads its first word as a
    subcommand or a folder (`HELD_POSITIONALS`) raises `HeldPositional` when that word is
    a held subcommand or no subcommand. A harness that passes nothing on (`passes_on`)
    refuses any token, `NoPassthrough`. `settings` is what the launch read of a passed-on
    `--settings` (`read_settings`); without it a text is judged and a file is not. For
    interactive Grok, the composer and named terminal host check the leader flags once
    they know whether the launch has a comms name."""
    tokens = list(tokens)
    if harness == "grok" and mode in (None, "interactive"):
        # Keep these in the launch's extra words. Only their generic check is deferred.
        tokens = [token for token in tokens if token != "--no-leader"
                  and _split_passed_flag(harness, token)[0] != "--leader"]
    if tokens and not passes_on(harness):
        raise NoPassthrough(harness, [str(token) for token in tokens])
    rows = [r for r in load(harness) if r.owned or r.posture]

    def keyed(table):
        found = {}
        for flag, entry in table.items():
            for key in _flag_keys(harness, flag):
                found.setdefault(key, entry)
        return found

    posture_flags = POSTURE_FLAGS.get(harness, {})
    held_flags = HELD_FLAGS.get(harness, {})
    standing_in = keyed(posture_flags)
    held = keyed(held_flags)
    held_values = keyed(HELD_VALUES.get(harness, {}))
    held_key_flags = {key for flag in HELD_KEYS.get(harness, ((), ()))[0]
                      for key in _flag_keys(harness, flag)}
    key_flags = {key for flag in POSTURE_KEYS.get(harness, ((), {}))[0]
                 for key in _flag_keys(harness, flag)}
    for i, token in enumerate(tokens):
        if harness == "opencode" and token == "--":
            break
        flag, attached = _split_passed_flag(harness, token)
        if flag is None:
            continue
        keys = _flag_keys(harness, flag)
        if harness == "opencode" and not keys:
            raise UnclassifiedFlag(flag)
        if flag in posture_flags:
            raise PostureFlag(posture_flags[flag], flag, harness, mode)
        if flag in held_flags:
            raise HeldFlag(flag, held_flags[flag], harness)
        for key in keys:
            if key in standing_in:
                raise PostureFlag(standing_in[key], flag, harness, mode)
        for key in keys:
            if key in held:
                raise HeldFlag(flag, held[key], harness)
        value = attached if attached is not None else (
            tokens[i + 1] if i + 1 < len(tokens) else None)
        for key in keys:
            if (value is not None and key in held_values
                    and value.strip().casefold() in held_values[key]):
                raise HeldValue(harness, f"{flag} {value}")
        if value is not None and any(key in held_key_flags for key in keys):
            refuse_held_keys(harness, [value])
        for row_ in rows:
            if _spells(harness, row_, flag, value):
                if (flag == SETTINGS_FLAG and row_.name == "settings"
                        or flag in UNJUDGED_FLAGS.get(harness, ())):
                    continue
                raise Owned(row_, flag, mode)
        if value is not None and any(key in key_flags for key in keys):
            refuse_posture_keys(harness, [value], mode)
        if value is not None and flag == SETTINGS_FLAG:
            passed = _passed_settings(harness, value, settings)
            if passed is not None:
                passed.refuse(harness, mode, off_posture=off_posture, source=source)
    words = HELD_POSITIONALS.get(harness, {}).get(mode or "")
    if words is not None:
        word = _first_word(harness, tokens, words.switches)
        if word is not None and word not in words.commands:
            raise HeldPositional(word, harness, str(mode))
    # A launch that does not allow such words has no settings key left to name here.
    found = unjudged_passed_words(harness, tokens, settings=settings)
    if found and not off_posture:
        raise UnjudgedFlag(found[0][0], source)
    if unjudged is not None:
        unjudged += [pair for pair in found if pair not in unjudged]
    if prompt_words:
        issues = passthrough_issues(harness, tokens, mode)
        if issues:
            raise PassedPrompt(harness, issues[0], source, rewritten, issues)


def _first_word(harness: str, tokens: Sequence[str],
                switches: frozenset[str]) -> str | None:
    """The first of `tokens` that is no flag and no flag's value, read as `Positionals`
    says, or None. A `--` ends the words: none after it is read."""
    takes_value = after_switch = False
    for token in tokens:
        if takes_value and (not token.startswith("-") or _YARGS_NUMBER.fullmatch(token)):
            takes_value = after_switch = False
            continue
        if after_switch and token in ("true", "false"):
            takes_value = after_switch = False
            continue
        takes_value = after_switch = False
        if token == "--":
            return None
        flag, attached = _split_passed_flag(harness, token)
        if flag is not None:
            if attached is None:
                takes_value, after_switch = _flag_value_state(harness, flag, switches)
            continue
        return token
    return None


def key_matches(pattern: str, key: str) -> bool:
    """Whether a config override's `key` is the `pattern`: the same key, or, for a
    pattern ending in `*`, a key that starts with the rest, compared case-blind; a
    pattern ending in `.*` also matches the bare name before the dot, case-blind."""
    if pattern.endswith(".*") and key.casefold() == pattern[:-2].casefold():
        return True
    if pattern.endswith("*"):
        return key.casefold().startswith(pattern[:-1].casefold())
    return key == pattern


_SETTING_KEY_PART = re.compile(r"[A-Za-z0-9_-]+")


def _setting_key_parts(key: str) -> tuple[str, ...] | None:
    """A TOML dotted key's parts, or None when it does not parse: bare parts, and
    quoted parts (`"..."` or `'...'`) that stay one part, dots and all."""
    parts: list[str] = []
    i = 0
    while True:
        if i >= len(key):
            return None
        if key[i] in "\"'":
            quote = key[i]
            if quote == '"':
                try:
                    part, used = json.JSONDecoder().raw_decode(key[i:])
                except ValueError:
                    return None
                if not isinstance(part, str):
                    return None
                i += used
            else:
                end = key.find("'", i + 1)
                if end < 0:
                    return None
                part, i = key[i + 1:end], end + 1
            parts.append(part)
        else:
            found = _SETTING_KEY_PART.match(key, i)
            if found is None:
                return None
            parts.append(found.group(0))
            i = found.end()
        if i == len(key):
            return tuple(parts)
        if key[i] != ".":
            return None
        i += 1
        if i == len(key):
            return None


def parse_setting(item: object, row: str | None = None) -> tuple[tuple[str, ...], object]:
    """One `items = "setting"` item as its key's parts and its value: `<key>=<value>`,
    the key a TOML dotted key (`_setting_key_parts`), the value read as a TOML value,
    else as the bare string. `BadValue` when the item has no `=` or its key does not
    parse, naming the item."""
    text = str(item)
    eq = -1
    quote = ""
    for i, char in enumerate(text):
        if quote:
            if char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char == "=":
            eq = i
            break
    parts = _setting_key_parts(text[:eq].strip()) if eq > 0 else None
    if parts is None:
        raise BadValue(row, f"the setting {text!r} is not <key>=<value> with a dotted "
                            "key", "give each item as <key>=<value>, a quoted key part "
                                   "staying one part")
    raw = text[eq + 1:].strip()
    try:
        value = tomllib.loads(f"v = {raw}")["v"]
    except Exception:  # noqa: BLE001  (not a TOML value: the bare string it is)
        value = raw
    return parts, value


def _path_matches(pattern: tuple[str, ...], parts: tuple[str, ...]) -> bool:
    """Whether a config path `parts` is at or under a refused `pattern`, part by
    part, `*` matching any one part; a pattern ending in `*` takes the bare name
    before it and every path under that name."""
    if pattern and pattern[-1] == "*":
        pattern = pattern[:-1]
    return len(parts) >= len(pattern) and all(
        want == "*" or want == got for want, got in zip(pattern, parts))


def _set_paths(parts: tuple[str, ...], value: object) -> list[tuple[str, ...]]:
    """Every path an item sets: its key's path and, for a table value, each path
    under it, the table's own path included."""
    paths = [parts]
    if isinstance(value, dict):
        for key, inner in value.items():
            paths += _set_paths(parts + (str(key),), inner)
    return paths


def config_refusals(harness: str) -> tuple[tuple[tuple[str, ...], str], ...]:
    """The config-object paths a `config` item of `harness` may not set, each with the
    words for what sets it, generated from the rows' `config_path` (its `<agent>` and
    `<item>` parts as `*`), `CONFIG_ROW_PATHS`, `POSTURE_KEYS` and
    `CONFIG_OWNED_KEYS`, so a row added later refuses its key. Posture paths name
    their posture row; owned keys name their owner."""
    found: dict[tuple[str, ...], str] = {}

    def add(parts: tuple[str, ...], owner: str) -> None:
        found.setdefault(tuple(parts), owner)

    for row_ in load(harness):
        if row_.config_path:
            add(tuple("*" if part in ("<agent>", "<item>") else part
                      for part in row_.config_path.split(".")), f"the {row_.name} row")
    for row_name, paths in CONFIG_ROW_PATHS.get(harness, {}).items():
        for parts in paths:
            add(parts, f"the {row_name} row")
    for pattern, row_name in POSTURE_KEYS.get(harness, ((), {}))[1].items():
        add(tuple(pattern.split(".")), f"the posture row {row_name}")
    for key, owner in CONFIG_OWNED_KEYS.get(harness, {}).items():
        add((key,), owner)
    return tuple(found.items())


def refuse_config_keys(harness: str, items: Iterable[object]) -> None:
    """Raise `ConfigKey` when a `config` item of `harness` sets a path at or under
    one `config_refusals` names, by its key or by a table value under its key,
    naming the row, the posture or the owner that sets it. Every other key
    passes."""
    refused = config_refusals(harness)
    if not refused:
        return
    for item in items:
        parts, value = parse_setting(item, "config")
        key = str(item).partition("=")[0].strip()
        best: tuple[int, int, str] | None = None
        for pattern, owner in refused:
            star = bool(pattern) and pattern[-1] == "*"
            core = pattern[:-1] if star else pattern
            for path in _set_paths(parts, value):
                if not _path_matches(pattern, path):
                    continue
                score = (len(pattern) if star and len(path) >= len(pattern)
                         else len(core), 0 if star else 1)
                if best is None or score > best[:2]:
                    best = (*score, owner)
        if best is not None:
            raise ConfigKey(key, best[2])


def refuse_posture_keys(harness: str, items: Iterable[object],
                        mode: str | None = None) -> None:
    """Raise `PostureKey` when a `key=value` config override of `items` has a key that
    sets what a posture row of `harness` sets (`POSTURE_KEYS`). A key that only starts
    with one is another key, unless the pattern ends in `*`: then it is a prefix,
    compared case-blind (a `.*` pattern also takes the bare name, `permissions`)."""
    _, keys = POSTURE_KEYS.get(harness, ((), {}))
    for item in items:
        key = str(item).partition("=")[0].strip()
        for pattern, row_name in keys.items():
            if key_matches(pattern, key):
                raise PostureKey(row_name, key, harness, mode)


def refuse_held_keys(harness: str, items: Iterable[object]) -> None:
    """Raise `HeldValue` when a config override has a key held for `harness`."""
    _, keys = HELD_KEYS.get(harness, ((), ()))
    for item in items:
        key = str(item).partition("=")[0].strip()
        for pattern in keys:
            if key_matches(pattern, key):
                raise HeldValue(harness, key)


#: How a settings value that could not be read is named among the keys the launcher
#: cannot judge.
COULDNT_BE_READ = "couldn't be read"


@dataclass(frozen=True)
class Settings:
    """The settings a launch gives its harness, as they were read once
    (`read_settings`), with what the launcher knows of each key. Every later step takes
    this value: the posture check, the composer, the run file and the lines a launch
    prints. None of them opens the file again.

    `row` is where the launch gives them: the `settings` row, or `extra_flags` for a
    passed-on `--settings`. `value` is what was given, a JSON text or a file's name.
    `content` is the object read, None when there is none, with `problem` saying why.
    `judged` is False for a file that is judged at the launch instead. `posture` holds
    each key that sets what a posture row sets, with that row, and `unjudged` each key
    the launcher cannot judge."""

    row: str
    value: str
    content: Mapping[str, object] | None = None
    problem: str | None = None
    judged: bool = True
    posture: tuple[tuple[str, str], ...] = ()
    unjudged: tuple[str, ...] = ()

    @property
    def off_posture(self) -> bool:
        """Whether a launch with these settings needs more than its default posture."""
        return bool(self.posture or self.unjudged)

    @property
    def pairs(self) -> tuple[tuple[str, str], ...]:
        """Each (word, reason) a launch that lets these settings through names."""
        return tuple((SETTINGS_FLAG if key == COULDNT_BE_READ else key, key)
                     for key in self.unjudged)

    def refuse(self, harness: str, mode: str | None = None, *, off_posture: bool = False,
               source: str = "the API", allow_off_posture: bool = True) -> None:
        """Raise `PostureKey` for a key that sets what a posture row sets, and
        `UnjudgedFlag` for one the launcher cannot judge unless `off_posture`."""
        for key, row_name in self.posture:
            raise PostureKey(row_name, key, harness, mode)
        if not off_posture:
            for word, why in self.pairs:
                raise UnjudgedFlag(word, source, allow_off_posture=allow_off_posture,
                                   unread=self if why == COULDNT_BE_READ else None)


#: Settings a check leaves to the launch that follows it.
SETTINGS_AT_LAUNCH = Settings("", "", judged=False)


def given_settings(values: Mapping[str, object]) -> tuple[str, str] | None:
    """Where a launch's values give its settings, and what they give: the `settings` row,
    or the `--settings` its passed-on flags carry; None when they give neither. `Refused`
    when they give both, since Claude reads only one of them."""
    row = str(values.get("settings") or "") or None
    passed = None
    extra = values.get(EXTRA)
    tokens = [str(token) for token in extra] if isinstance(extra, (list, tuple)) else []
    for i, token in enumerate(tokens):
        if token.startswith(SETTINGS_FLAG + "="):
            passed = token.split("=", 1)[1]
            break
        if token == SETTINGS_FLAG and i + 1 < len(tokens):
            passed = tokens[i + 1]
            break
    if row is not None and passed is not None:
        raise Refused("settings", f"the settings row {row} and the passed-on "
                      f"--settings {passed} both give this launch's settings, "
                      "and Claude reads only one",
                      "give the settings once: in the settings row, or as a "
                      "passed-on --settings")
    if row is not None:
        return "settings", row
    return None if passed is None else (EXTRA, passed)


def settings_text(value: str) -> bool:
    """Whether a `--settings` value is a JSON text, not a file's name."""
    return value.lstrip().startswith("{")


def unread_hint(value: str) -> str:
    """What to do about a `--settings` value that could not be read."""
    return ("pass a JSON object or a settings file, or leave --settings out"
            if settings_text(value) else "fix the file, or leave --settings out")


def read_settings(harness: str, values: Mapping[str, object], *,
                  cwd: str | None) -> Settings | None:
    """The settings `values` give a `harness` launch, read and judged: the one place a
    settings file is opened. `cwd` is the launch's working folder, which a relative name
    is read against. None says that there is no launch yet: a text is judged, and a file
    whose name is absolute or under `~` and that is there to read; any other file is left
    to the launch (`judged` False). None when `values` give no settings."""
    given = given_settings(values)
    if given is None:
        return None
    row_name, value = given
    if settings_text(value):
        try:
            content = json.loads(value)
        except ValueError as exc:
            return _unread(row_name, value, f"--settings {value} is not JSON: {exc}")
        return _judged(harness, row_name, value, content)
    path = Path(value).expanduser()
    if not path.is_absolute():
        if cwd is None:
            return Settings(row_name, value, judged=False)
        path = Path(cwd) / path
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        if cwd is None and isinstance(exc, (FileNotFoundError, NotADirectoryError)):
            return Settings(row_name, value, judged=False)
        return _unread(row_name, value,
                       f"the --settings file {path} can't be read as JSON: {exc}")
    if not isinstance(content, dict):
        return _unread(row_name, value, f"the --settings file {path} is not a JSON object")
    return _judged(harness, row_name, value, content)


def _unread(row_name: str, value: str, problem: str) -> Settings:
    return Settings(row_name, value, problem=problem, unjudged=(COULDNT_BE_READ,))


def _judged(harness: str, row_name: str, value: str,
            content: Mapping[str, object]) -> Settings:
    """`content` judged key by key: each top-level key, and each under `permissions`."""
    entries = POSTURE_SETTINGS.get(harness)
    if entries is None:
        return Settings(row_name, value, content)
    posture: list[tuple[str, str]] = []
    unjudged: list[str] = []
    for key, inner in content.items():
        if key != "permissions":
            if key not in SETTINGS_KNOWN:
                unjudged.append(str(key))
        elif isinstance(inner, dict):
            posture += [(f"permissions.{sub}", entries[sub]) for sub in inner
                        if sub in entries]
            unjudged += [f"permissions.{sub}" for sub in inner
                         if sub not in entries and sub not in SETTINGS_PERMISSIONS_KNOWN]
    return Settings(row_name, value, content, posture=tuple(posture),
                    unjudged=tuple(unjudged))


def _passed_settings(harness: str, value: str, settings: Settings | None
                     ) -> Settings | None:
    """What is known of one passed-on `--settings` value: the launch's own `settings`
    when it is theirs, else a text judged here. A file is never opened here, so one that
    `settings` does not hold is None: the launch that reads it judges it."""
    if harness not in POSTURE_SETTINGS:
        return None
    if settings is not None and (not settings.judged or settings.value == value):
        return settings if settings.judged else None
    if settings_text(value):
        return read_settings(harness, {EXTRA: [f"{SETTINGS_FLAG}={value}"]}, cwd=None)
    return None


_YARGS_NUMBER = re.compile(r"-(?:\d+(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?", re.IGNORECASE)


def _split_flag(token: str) -> tuple:
    if token.startswith("--") and len(token) > 2:
        flag, eq, rest = token.partition("=")
        return flag, (rest if eq else None)
    if token.startswith("-") and len(token) >= 2 and token[1] != "-":
        return token[:2], (token[2:].removeprefix("=") or None)
    return None, None


def _split_passed_flag(harness: str, token: str) -> tuple[str | None, str | None]:
    """Split one passed-on flag from its attached `=value`. OpenCode's yargs reads a
    short token as a group, so its full spelling stays intact for `_flag_keys`. Pi reads
    each short token whole (`-ne` is its own flag, never `-n` with a value), so its
    spelling stays intact too."""
    if harness == "pi" and token.startswith("-") and len(token) >= 2 and token[1] != "-":
        return token, None
    if harness != "opencode":
        return _split_flag(token)
    if _YARGS_NUMBER.fullmatch(token):
        return None, None
    if ((token.startswith("--") and len(token) > 2)
            or (token.startswith("-") and len(token) >= 2 and token[1] != "-")):
        flag, eq, rest = token.partition("=")
        return flag, (rest if eq else None)
    return None, None


def _camel_key(name: str) -> str:
    """A yargs key after camel-case expansion."""
    if name in (name.lower(), name.upper()):
        name = name.lower()
    head, *rest = re.split(r"[-_]", name)
    return head + "".join(part[:1].upper() + part[1:] for part in rest)


def _kebab_key(name: str) -> str:
    """A camelCase yargs key in its dashed form."""
    return re.sub(r"(?<!^)([A-Z])", r"-\1", name).lower()


def _flag_keys(harness: str, flag: str) -> tuple[str, ...]:
    """Every key `harness` can set from `flag`, in parser order.

    Other harnesses compare the flag as spelled. OpenCode's yargs strips the dashes and
    an attached value, takes the part before a dot, applies boolean negation and
    camel-case expansion, expands aliases, and treats each letter of a short group as a
    key. An empty tuple means the OpenCode spelling is not one of the forms classified
    here.
    """
    if harness != "opencode":
        return (flag,)
    if flag.startswith("---"):
        return ()
    if flag.startswith("--"):
        names = [flag[2:].split("=", 1)[0].split(".", 1)[0]]
    elif flag.startswith("-"):
        name = flag[1:].split("=", 1)[0]
        if "." in name:
            head = name.split(".", 1)[0]
            if len(head) != 1:
                return ()
            names = [head]
        elif name.isalnum():
            names = list(name)
        else:
            return ()
    else:
        return ()

    found: list[str] = []

    def add(key: str) -> None:
        if key and key not in found:
            found.append(key)

    for name in names:
        if name.startswith("no-"):
            name = name[3:]
        add(name)
        if "-" in name:
            camel = _camel_key(name)
            add(camel)
            add(_kebab_key(camel))
        elif name != name.lower() and name != name.upper():
            add(_kebab_key(name))
    for key in tuple(found):
        alias = OPENCODE_YARGS_ALIASES.get(key)
        if alias is not None:
            add(alias)
        for short, long in OPENCODE_YARGS_ALIASES.items():
            if key == long:
                add(short)
    return tuple(found)


def _row_flag_class(row_: Row) -> str:
    """How one occurrence of a catalog row's flag takes a value."""
    if row_.type == "bool":
        return "none"
    if row_.optional_value:
        return "optional"
    if row_.type == "list" and row_.variadic:
        return "several"
    return "one"


@cache
def _passthrough_classes(harness: str) -> Mapping[str, str]:
    """The pass-through flag classes by parser key, including catalog rows."""
    found: dict[str, str] = {}

    def add(flag: str, class_: str) -> None:
        if not flag:
            return
        for key in _flag_keys(harness, flag):
            found.setdefault(key, class_)

    for flag, class_ in PASSTHROUGH_FLAG_CLASSES.get(harness, {}).items():
        add(flag, class_)
    for row_ in load(harness):
        class_ = _row_flag_class(row_)
        for spelling in row_.modes.values():
            # A switch spelled with a value (the host's `--option web_search=...`) is a
            # flag that takes that one value.
            valued = row_.type == "bool" and spelling.value is not None
            add(spelling.flag, "one" if valued else class_)
            if spelling.flag == row_.flag:
                for alias in row_.aliases:
                    add(alias, class_)
    for mode in load(harness).modes.values():
        if mode.prompt_flag:
            add(mode.prompt_flag, "prompt")
    return MappingProxyType(found)


def _passthrough_flag_class(harness: str, flag: str) -> str | None:
    """The class of `flag`, including OpenCode's aliases and negated forms."""
    direct = PASSTHROUGH_FLAG_CLASSES.get(harness, {}).get(flag)
    if direct is not None:
        return direct
    classes = _passthrough_classes(harness)
    got = {classes[key] for key in _flag_keys(harness, flag) if key in classes}
    return next(iter(got)) if len(got) == 1 else None


def _short_group_class(harness: str, flag: str) -> tuple[str | None, bool]:
    """The last class of an OpenCode short group and whether an earlier letter takes a
    value. Other harnesses do not group short flags."""
    if harness != "opencode" or not flag.startswith("-") or flag.startswith("--"):
        return _passthrough_flag_class(harness, flag), False
    body = flag[1:]
    if not body.isalnum() or len(body) < 2:
        return _passthrough_flag_class(harness, flag), False
    last: str | None = None
    for position, char in enumerate(body):
        class_ = _passthrough_flag_class(harness, f"-{char}")
        if class_ in {"one", "optional", "prompt", "several"}:
            if position != len(body) - 1:
                return class_, True
            last = class_
        elif position == len(body) - 1:
            last = class_
    return last, False


def passthrough_issues(harness: str, tokens: Sequence[str],
                       mode: str | None = None) -> tuple[PassthroughIssue, ...]:
    """Walk passed-on `tokens` as the harness does and return every prompt position or
    span whose place cannot be known. This does not apply the refusal; replays use the
    same walk to leave complete spans out."""
    tokens = tuple(str(token) for token in tokens)
    positionals = HELD_POSITIONALS.get(harness, {}).get(mode or "")

    def split(token: str) -> tuple[str | None, str | None]:
        if token == "-":
            return None, None
        flag, attached = _split_passed_flag(harness, token)
        if flag is None and token.startswith("-"):
            return token, None
        return flag, attached

    states = (False, True) if positionals is not None else (False,)
    memo: dict[tuple[int, bool], tuple[PassthroughIssue, ...]] = {
        (len(tokens), seen): () for seen in states
    }
    for i in range(len(tokens) - 1, -1, -1):
        token = tokens[i]
        for first_position_seen in states:
            next_issues = memo[(i + 1, first_position_seen)]
            if token == "--":
                memo[(i, first_position_seen)] = (
                    PassthroughIssue(i, len(tokens), "separator", token),)
                continue
            flag, attached = split(token)
            if flag is None:
                if positionals is not None and not first_position_seen:
                    # The held-position refusal gives a command or folder its precise
                    # words; this walk only remembers that the position was consumed.
                    memo[(i, first_position_seen)] = memo[(i + 1, True)]
                else:
                    memo[(i, first_position_seen)] = (
                        PassthroughIssue(i, i + 1, "prompt", token), *next_issues)
                continue

            class_, bad_group = _short_group_class(harness, flag)
            if bad_group:
                memo[(i, first_position_seen)] = (
                    PassthroughIssue(i, i + 1, "unclear", token, flag), *next_issues)
                continue
            if class_ == "prompt":
                stop = i + 1
                if attached is None and stop < len(tokens):
                    next_flag, _ = split(tokens[stop])
                    if next_flag is None and tokens[stop] != "--":
                        stop += 1
                memo[(i, first_position_seen)] = (
                    PassthroughIssue(i, stop, "prompt", token, flag),
                    *memo[(stop, first_position_seen)])
                continue
            if class_ == "none":
                memo[(i, first_position_seen)] = ((
                    PassthroughIssue(i, i + 1, "unclear", token, flag), *next_issues)
                    if attached is not None else next_issues)
                continue
            if class_ == "one":
                if attached is not None or i + 1 == len(tokens):
                    memo[(i, first_position_seen)] = next_issues
                    continue
                next_flag, _ = split(tokens[i + 1])
                if next_flag is None and tokens[i + 1] != "--":
                    memo[(i, first_position_seen)] = memo[(i + 2, first_position_seen)]
                    continue
                # The next word has two readings: this flag's value, or a flag of its
                # own. Keep the answer for each start so later branches reuse it, each
                # issue once: both readings share most of their issues.
                memo[(i, first_position_seen)] = tuple(dict.fromkeys((
                    *memo[(i + 2, first_position_seen)], *next_issues)))
                continue
            if class_ in {"optional", "several"} and attached is not None:
                memo[(i, first_position_seen)] = next_issues
                continue
            if class_ in {"optional", "several"}:
                stop = i + 1
                while stop < len(tokens):
                    next_flag, _ = split(tokens[stop])
                    if next_flag is not None or tokens[stop] == "--":
                        break
                    stop += 1
                if stop > i + 1:
                    memo[(i, first_position_seen)] = (
                        PassthroughIssue(i, stop, "unclear", tokens[i + 1], flag),
                        *memo[(stop, first_position_seen)])
                else:
                    memo[(i, first_position_seen)] = next_issues
                continue

            # An unknown flag passes only by itself. An attached or following value has
            # no safe boundary, so the whole contiguous span stays together.
            if attached is not None:
                memo[(i, first_position_seen)] = (
                    PassthroughIssue(i, i + 1, "unclear", token, flag), *next_issues)
                continue
            stop = i + 1
            while stop < len(tokens):
                next_flag, _ = split(tokens[stop])
                if next_flag is not None or tokens[stop] == "--":
                    break
                stop += 1
            if stop > i + 1:
                memo[(i, first_position_seen)] = (
                    PassthroughIssue(i, stop, "unclear", tokens[i + 1], flag),
                    *memo[(stop, first_position_seen)])
            else:
                memo[(i, first_position_seen)] = next_issues
    return tuple(dict.fromkeys(memo.get((0, False), ())))


def _flag_value_state(harness: str, flag: str,
                      switches: frozenset[str]) -> tuple[bool, bool]:
    """Whether yargs takes the next word as `flag`'s value, or takes an optional
    `true` or `false` after a known boolean."""
    if harness != "opencode":
        is_switch = flag in switches or flag.startswith("--no-")
        return not is_switch, is_switch
    if flag.startswith("--no-"):
        return False, False
    if flag.startswith("--"):
        is_switch = flag in switches
    else:
        body = flag[1:]
        for position, char in enumerate(body):
            if char.isdigit() and position and body[position - 1].isalpha():
                return False, False
        last = body if "." in body else body[-1:]
        is_switch = f"-{last}" in switches
    return not is_switch, is_switch


def _spells(harness: str, row_: Row, flag: str, value: str | None) -> bool:
    for spelling in row_.modes.values():
        names_ = {spelling.flag}
        if spelling.flag == row_.flag:
            names_.update(row_.aliases)
        passed = set(_flag_keys(harness, flag))
        known = {key for name in names_ for key in _flag_keys(harness, name)}
        if passed.isdisjoint(known):
            continue
        pattern = spelling.key_pattern()
        if pattern is None:
            return True
        if value is not None and pattern.fullmatch(value.split("=", 1)[0]):
            return True
    return False


def _refuse_unoffered(harness, unknown, avail) -> None:
    hidden = {r.option: r for r in [*launcher(), *load(harness)]
              if r.retired is None and not r.owned and not r.taken_on(avail, harness)}
    for token in unknown:
        found = hidden.get(token.split("=", 1)[0])
        if found is not None:
            raise NeedsModule(found, *(found.untaken(avail, harness) or ()))


# -- the --help diff ------------------------------------------------------------------

def help_flags(text: str) -> frozenset[str]:
    """The flag spellings a `--help` text lists: from its `Options:` heading to the end
    (the whole text when it has none), so a second heading of flags after it is read
    too, each line that starts, within six spaces, with a flag."""
    lines = text.splitlines()
    start = next((i + 1 for i, line in enumerate(lines) if line.strip() == "Options:"
                  and not line[:1].isspace()), None)
    if start is not None:
        lines = lines[start:]
    found: set[str] = set()
    for line in lines:
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        if indent > 6 or not _FLAG.match(stripped):
            continue
        head = re.split(r"\s{2,}", stripped, maxsplit=1)[0]
        for piece in head.split(","):
            word = re.split(r"[\s<\[=]", piece.strip(), maxsplit=1)[0]
            if _FLAG.fullmatch(word):
                found.add(word)
    return frozenset(found)


def help_flag_shapes(text: str) -> dict[str, str]:
    """The value shape a `--help` text shows for each flag it lists: `one` when a
    required value follows, `optional` when a bracketed one does, else `none`."""
    shapes: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        match = _FLAG.match(stripped)
        if not match:
            continue
        head = re.split(r"\s{2,}", stripped, maxsplit=1)[0]
        pieces = [piece.strip() for piece in head.split(",") if piece.strip()]
        for piece in pieces:
            parts = piece.split(None, 1)
            word = re.split(r"[<\[=]", parts[0], maxsplit=1)[0]
            if not _FLAG.fullmatch(word):
                continue
            rest = (parts[1] if len(parts) > 1 else "") + (
                "=" if "=" in parts[0] else "")
            shapes[word] = ("optional" if rest.lstrip().startswith("[")
                            else "one" if rest.strip() else "none")
    return shapes


@dataclass(frozen=True)
class HelpDiff:
    """One `--help` compared with the catalog. `missing` is set when the command is not
    on PATH, `error` when its help could not be read."""

    help: Help
    version: str | None = None
    removed: tuple[str, ...] = ()
    added: tuple[str, ...] = ()
    gone: tuple[str, ...] = ()
    mismatched: tuple[str, ...] = ()
    missing: bool = False
    error: str | None = None

    @property
    def command(self) -> str:
        return " ".join(self.help.command)


@dataclass(frozen=True)
class Diff:
    """A harness's `--help` texts against its catalog. `removed` flags (a row's spelling
    the help no longer lists) fail; `added` (listed but unknown to the catalog) and
    `gone` (an `others` flag no longer listed) warn."""

    harness: str
    helps: tuple[HelpDiff, ...]

    @property
    def missing(self) -> bool:
        return any(h.missing for h in self.helps)

    @property
    def clean(self) -> bool:
        return all(not (h.removed or h.added or h.gone or h.missing or h.error)
                   for h in self.helps)


Reader = Callable[[Sequence[str]], str | None]


def diff(harness: str, *, read: Reader | None = None) -> Diff:
    """Run each `--help` the catalog of `harness` is checked against and compare the
    flags it lists with the catalog's: each mode's spellings of its rows (hidden rows
    skipped, rows whose `since` is newer than the installed version, and an `acp` mode's
    `--mode`, turns' ACP host's own, where the help's `others` don't name it), their
    aliases, each mode's `prompt_flag`, and the help's `others`. turns' host grammar is
    not diffed.

    `read(argv)` returns a command's output, or None when the command is not on PATH; it
    raises `OSError` or `subprocess.SubprocessError` when the command cannot run. The
    default runs it with `moxi.proc.run`, without the catalog's `env_remove` names in its
    environment, as a launch's harness runs."""
    catalog = load(harness)
    read = read or (lambda argv: _run_help(argv, remove=catalog.env_remove))
    versions: dict = {}
    return Diff(harness, tuple(_diff_one(catalog, help_, read, versions)
                               for help_ in catalog.helps))


def _diff_one(catalog: Catalog, help_: Help, read: Reader, versions: dict) -> HelpDiff:
    import subprocess

    exe = help_.command[0]
    try:
        text = read(list(help_.command))
        if text is None:
            return HelpDiff(help_, missing=True)
        if exe not in versions:
            versions[exe] = read([exe, "--version"])
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as exc:
        return HelpDiff(help_, error=f"{' '.join(help_.command)} could not run: {exc}")
    found = help_flags(text)
    if not found:
        return HelpDiff(help_, error=f"{' '.join(help_.command)} lists no flags")
    match = _VERSION.search(versions[exe] or "")
    version = match.group(0) if match else None
    expected: set = set()
    known: set = set(help_.others)
    for mode in help_.modes:
        prompt_flag = catalog.modes[mode].prompt_flag if mode in catalog.modes else None
        if prompt_flag is not None:
            expected.add(prompt_flag)
            known.add(prompt_flag)
    for row_ in catalog:
        for mode in help_.modes:
            spelling = row_.modes.get(mode)
            if spelling is None or not spelling.flag:
                continue
            known.add(spelling.flag)
            if spelling.flag == row_.flag:
                known.update(row_.aliases)
            if row_.hidden or row_.retired is not None or _newer(row_.since, version):
                continue
            if mode == "acp" and spelling.flag in ("--mode", "--model") \
                    and spelling.flag not in help_.others:
                continue  # turns' ACP host's own flag, not the harness's
            expected.add(spelling.flag)
    shapes = help_flag_shapes(text)
    classes = PASSTHROUGH_FLAG_CLASSES.get(catalog.harness, {})
    row_flags = {spelling.flag for row_ in catalog for spelling in row_.modes.values()}
    mismatched = tuple(sorted(
        flag for flag, shown in shapes.items()
        if flag in classes and classes[flag] != shown and flag not in row_flags
        and not (classes[flag] == "several" and shown in ("one", "optional"))
        and not (classes[flag] == "prompt" and shown in ("one", "optional"))))
    return HelpDiff(help_, version=version,
                    removed=tuple(sorted(expected - found)),
                    added=tuple(sorted(found - known)),
                    gone=tuple(sorted(help_.others - found)),
                    mismatched=mismatched)


def _newer(since: str | None, version: str | None) -> bool:
    if since is None or version is None:
        return False
    return _version_key(since) > _version_key(version)


def _version_key(text: str) -> tuple:
    return tuple(int(part) for part in text.split("."))


def _run_help(argv: Sequence[str], *, remove: Sequence[str] = ()) -> str | None:
    """`argv`'s output, run with this process's environment less the names `remove`
    lists (case-blind on Windows); None when its command is not on PATH."""
    read = _read_help(argv, remove=remove)
    return None if read is None else read[1]


def _read_help(argv: Sequence[str], *,
               remove: Sequence[str] = ()) -> tuple[int, str] | None:
    """`argv`'s exit status and output, run as `_run_help` runs it; None when its
    command is not on PATH."""
    import shutil

    from moxi import proc

    exe = shutil.which(argv[0])
    if exe is None:
        return None
    env = None
    if remove:
        norm = str.upper if os.name == "nt" else (lambda name: name)
        gone = {norm(name) for name in remove}
        env = {name: value for name, value in os.environ.items() if norm(name) not in gone}
    done = proc.run([exe, *argv[1:]], timeout_s=HELP_TIMEOUT, env=env)
    return done.returncode, ((done.stdout or b"").decode("utf-8")
                             + (done.stderr or b"").decode("utf-8"))


# -- what asks less -------------------------------------------------------------------

def marks(row_: Row) -> tuple[str, ...]:
    """A row's `asks_less` as it is read: `*`, any value, for a row that has none."""
    return (ANY_VALUE,) if row_.asks_less is None else row_.asks_less


def harmless_entries(row_: Row) -> tuple[str, ...]:
    """The entries or keys a `BY_ENTRY` row's function takes as harmless, sorted."""
    harness = row_.harness or LAUNCHER
    if row_.name == "settings":
        if harness not in POSTURE_SETTINGS:
            return ()
        known = [*sorted(SETTINGS_KNOWN),
                 *(f"permissions.{key}" for key in sorted(SETTINGS_PERMISSIONS_KNOWN))]
        return tuple(key for key in known if key not in SETTINGS_ASKING_LESS)
    if row_.name in (EXTRA, "permission"):
        return ()
    return tuple(sorted(CONFIG_HARMLESS.get(harness, ())))


def mark_words(row_: Row) -> tuple[str, ...]:
    """Each of a row's marks (`marks`) in the words the catalog prints: a value as it is,
    a list's entry as an entry, and the marks that are no value said in words."""
    out: list[str] = []
    for mark in marks(row_):
        if mark == ANY_VALUE:
            out.append("any value")
        elif mark == DROPS_DEFAULTS:
            out.append(_drops_words(row_))
        elif mark == ADDS_TO_DEFAULTS:
            out.append("an entry that a list your defaults set leaves out, or no list "
                       "where they set one")
        elif mark == BY_ENTRY:
            out.append(_by_entry_words(row_))
        elif mark == START_DIR:
            out.append("a folder other than the one the launch takes anyway, where its "
                       "own files for the tool allow something or nobody can tell")
        elif row_.type == "list":
            out.append(f"an entry starting {mark[:-1]}" if mark.endswith("*")
                       else f"an entry ending {mark[1:]}" if mark.startswith("*")
                       else f"an entry {mark}")
        else:
            out.append(mark)
    return tuple(out)


def _drops_words(row_: Row) -> str:
    if row_.name == "settings":
        return ("settings that lose an ask or deny rule, a sandbox or a mode your "
                "defaults' settings hold")
    if row_.name == "permission":
        return "one that drops an ask or deny entry your defaults list"
    if row_.name == HEADLESS_EXIT_ROW:
        return "one that drops or lengthens the after= bound your defaults set"
    if row_.type == "list":
        return "one that drops an entry your defaults list"
    return "a value other than the limit your defaults set"


def _by_entry_words(row_: Row) -> str:
    harmless = harmless_entries(row_)
    if row_.name == "settings":
        return "any key but " + " ".join(harmless) if harmless else "any key"
    if row_.name == "permission":
        return "an entry that allows, however it is spelled"
    if row_.name != EXTRA:
        return "any entry but one setting " + " ".join(harmless)
    words = [f"{harness}'s {' '.join(sorted(found))}"
             for harness, found in sorted(PASSED_HARMLESS.items())]
    words += [f"a {harness} config override of a key its config takes as harmless"
              for harness in sorted(CONFIG_HARMLESS)]
    return "any word but " + " and ".join(words)


def settings_asking_less(harness: str, value: str, *, cwd: str | None = None,
                         base: str | None = None) -> tuple[str, ...]:
    """The keys of a `settings` value that ask less, judged as the launch judges them
    (`read_settings`): each key that sets what a posture row sets, each the launcher
    can't judge and each `SETTINGS_ASKING_LESS` names, or, for a harness whose keys the
    launcher doesn't know, every key. The value itself when it can't be read, or is a
    file a launch reads later. With `base`, the settings the launch would take without
    the value (your `[defaults]`'), each restriction of them the value loses too
    (`settings_dropped`)."""
    if not value:
        return ()
    found = read_settings(harness, {"settings": value}, cwd=cwd)
    if found is None:
        return ()
    if not found.judged or found.content is None:
        return (value,)
    if harness not in POSTURE_SETTINGS:
        return tuple(str(key) for key in found.content)
    inner = found.content.get("permissions")
    keys = [*found.content, *(f"permissions.{key}" for key in inner)] \
        if isinstance(inner, dict) else list(found.content)
    out = [key for key, _ in found.posture] + list(found.unjudged)
    out += [key for key in keys if key in SETTINGS_ASKING_LESS and key not in out]
    if base:
        out += settings_dropped(harness, found.content, base, cwd=cwd)
    return tuple(out)


def settings_dropped(harness: str, content: Mapping[str, object], base: str, *,
                     cwd: str | None = None) -> tuple[str, ...]:
    """What of the restrictions the settings `base` hold settings `content` in their
    place lose: each `ask` and `deny` rule it leaves out, and a mode or a sandbox it
    changes or leaves out, each as `without KEY VALUE`. `base` whole when it can't be
    read, or is a file a launch reads later: nobody can tell what it held."""
    earlier = read_settings(harness, {"settings": base}, cwd=cwd)
    if earlier is None:
        return ()
    if not earlier.judged or earlier.content is None:
        return (f"without {base}",)

    def table(found: Mapping[str, object]) -> Mapping[str, object]:
        inner = found.get("permissions")
        return inner if isinstance(inner, dict) else {}

    before, now = table(earlier.content), table(content)
    out: list[str] = []
    for rule in SETTINGS_RESTRICTING_RULES:
        held = before.get(rule)
        kept = now.get(rule)
        kept = kept if isinstance(kept, list) else []
        for entry in held if isinstance(held, list) else ([] if held is None else [held]):
            if entry not in kept:
                out.append(f"without permissions.{rule} {_shown_json(entry)}")
    for key in SETTINGS_RESTRICTING_KEYS:
        head, _, sub = key.partition(".")
        held = before.get(sub) if sub else earlier.content.get(head)
        if held is not None and (now.get(sub) if sub else content.get(head)) != held:
            out.append(f"without {key} {_shown_json(held)}")
    return tuple(out)


def _shown_json(value: object) -> str:
    return value if isinstance(value, str) else json.dumps(value, sort_keys=True)


def _harmless_config(harness: str, item: str) -> bool:
    try:
        parts, value = parse_setting(item, "config")
    except BadValue:
        return False
    return ".".join(parts) in CONFIG_HARMLESS.get(harness, ()) and not isinstance(value, dict)


def _permission(item: str) -> tuple[tuple[str, ...], object] | None:
    """An OpenCode `permission` item as the launch reads it (`parse_setting`), or None
    when it doesn't parse."""
    try:
        return parse_setting(item, "permission")
    except BadValue:
        return None


def entries_asking_less(harness: str, name: str, entries: Sequence[object]
                        ) -> tuple[str, ...]:
    """The entries of a `config` list, of an OpenCode `permission` list, or of passed-on
    words (`extra_flags`), that ask less for a `harness` launch: every entry but the
    harmless ones (`CONFIG_HARMLESS`, `PASSED_HARMLESS`); of `permission`, each entry
    that, read as the launch reads it, allows, or that doesn't read as ask or deny. A
    config override passed on (Codex's `-c key=value`) is judged as a `config` entry,
    and a marked one is named with its flag."""
    words = [str(entry) for entry in entries]
    if name == "permission":
        return tuple(word for word in words
                     if (found := _permission(word)) is None or found[1] not in RESTRICTING)
    if name != EXTRA:
        return tuple(word for word in words if not _harmless_config(harness, word))
    flags = POSTURE_KEYS.get(harness, ((), {}))[0] if harness in CONFIG_HARMLESS else ()
    harmless = PASSED_HARMLESS.get(harness, frozenset())
    out: list[str] = []
    i = 0
    while i < len(words):
        word = words[i]
        if word in flags and i + 1 < len(words):
            if not _harmless_config(harness, words[i + 1]):
                out.append(f"{word} {words[i + 1]}")
            i += 2
            continue
        flag, attached = word.partition("=")[0], word.partition("=")[2]
        if flag in flags and flag.startswith("--") and attached:
            if not _harmless_config(harness, attached):
                out.append(word)
        elif word not in harmless:
            out.append(word)
        i += 1
    return tuple(out)


#: The OpenCode permission actions that hold a call back: `deny` holds it back further
#: than `ask`.
RESTRICTING = ("ask", "deny")
#: The launcher row holding a headless launch's exit rule.
HEADLESS_EXIT_ROW = "headless_exit"


def _dropped(row_: Row, harness: str, earlier: list[str], entries: list[str]
             ) -> list[str]:
    """The entries of `earlier`, your `[defaults]`' list, that `entries` in its place
    drop, each as `without ENTRY`, read as the launch reads the row: of an OpenCode
    `permission`, each ask or deny entry no entry for its key keeps as strict; of a
    `headless_exit`, its `after=` bound, when the rule comms reads has none or a later
    one; of any other row, each entry left out."""
    if row_.name == "permission":
        kept = [found for entry in entries if (found := _permission(entry)) is not None]
        out = []
        for entry in earlier:
            found = _permission(entry)
            if found is None:
                if entry not in entries:
                    out.append(f"without {entry}")
                continue
            parts, action = found
            if action in RESTRICTING and not any(
                    key == parts and (now == action or now == "deny") for key, now in kept):
                out.append(f"without {entry}")
        return out
    if row_.name == HEADLESS_EXIT_ROW:
        moved = _exit_bound_dropped(harness, earlier, entries)
        if moved is not None:
            return moved
    return [f"without {entry}" for entry in earlier if entry not in entries]


def _exit_bound_dropped(harness: str, earlier: list[str], entries: list[str]
                        ) -> list[str] | None:
    """Whether `entries`, an exit rule in place of `earlier`, drops or lengthens its
    `after=` bound, read by comms' own parser (`parse_exit`): the bound's entries as
    `without ENTRY`, or []. None when comms can't read either rule."""
    from .presets import comms_api

    parse = getattr(comms_api(), "parse_exit", None)
    if parse is None:
        return None
    try:
        before, now = parse(earlier, harness=harness), parse(entries, harness=harness)
    except (TypeError, ValueError):
        return None
    bound, held = getattr(before, "after_s", None), getattr(now, "after_s", None)
    if bound is None or (held is not None and held <= bound):
        return []
    return [f"without {entry}" for entry in earlier if entry.partition("=")[0] == "after"]


def _entry_marked(mark: str, entry: str) -> bool:
    if mark.endswith("*"):
        return entry.startswith(mark[:-1])
    if mark.startswith("*"):
        return entry.endswith(mark[1:])
    return entry == mark


def _same_dir(one: object, other: object) -> bool:
    """Whether two folders are spelled as one, read with `~` and without reading disk."""
    if not one or not other:
        return False

    def norm(path: object) -> str:
        return os.path.normcase(os.path.normpath(os.path.expanduser(str(path))))

    return norm(one) == norm(other)


def asks_less(row_: Row, value: object, *, harness: str | None = None,
              base: object = None, cwd: str | None = None,
              start_dir_allows: bool | None = None) -> tuple[str, ...]:
    """What of `value`, set on `row_` for a `harness` launch, asks less, by the row's
    marks (`marks`): nothing for a value that is the one the launch would take without
    it, `base` (your `[defaults]`' value; the row's default when None), so a shipped
    default never counts against itself. A value the row's own check refuses is named,
    as is a scalar that is marked; a list names each marked entry, and each entry of
    `base` it drops or, where `base` lists some, each it adds (and no list at all), where
    the row marks those. A folder row (`START_DIR`) names a folder other than the one the
    launch takes anyway (`base`, else `cwd`) unless the caller's `start_dir_allows` says its
    files for the tool allow nothing; without that answer it counts. Empty: it asks
    nothing less."""
    base = row_.default if base is None else base
    if value == base or (value in (None, "", []) and base in (None, "", [])):
        return ()
    harness = harness or row_.harness or LAUNCHER
    found = marks(row_)
    shown = _spelled(value)
    try:
        row_.check(list(value) if isinstance(value, tuple) else value)
    except BadValue:
        return (shown,)
    if row_.type == "list":
        entries = [str(entry) for entry in value]
        if ANY_VALUE in found:
            return tuple(entries) or ("[]",)
        earlier = [str(entry) for entry in base] if isinstance(base, (list, tuple)) else []
        out = [entry for entry in entries
               if any(_entry_marked(mark, entry) for mark in found
                      if mark not in (DROPS_DEFAULTS, ADDS_TO_DEFAULTS, BY_ENTRY))]
        if BY_ENTRY in found:
            out += [entry for entry in entries_asking_less(harness, row_.name, entries)
                    if entry not in out]
        if DROPS_DEFAULTS in found:
            out += _dropped(row_, harness, earlier, entries)
        if ADDS_TO_DEFAULTS in found and earlier:
            out += [entry for entry in entries if entry not in earlier and entry not in out]
            if not entries:
                out.append("[]")
        return tuple(out)
    if ANY_VALUE in found:
        return (shown,)
    if START_DIR in found:
        if row_.name == "cwd" and _same_dir(value, base or cwd):
            return ()
        return () if start_dir_allows is False else (shown,)
    if BY_ENTRY in found:
        return settings_asking_less(
            harness, str(value), cwd=cwd,
            base=str(base) if DROPS_DEFAULTS in found and base != row_.default else None)
    if shown in found:
        return (shown,)
    if DROPS_DEFAULTS in found and base != row_.default:
        return (shown,)
    return ()


def _spelled(value: object) -> str:
    """A value as the command line spells it: `true`/`false`, a number's digits, a string
    as it is."""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


# -- describing -----------------------------------------------------------------------

def not_offered(row_: Row, available: Callable[[str], bool] | None = None,
                harness: str | None = None, target: object = None
                ) -> tuple[str, str] | None:
    """Why a live row is not offered for a `harness` launch on `target` (None: the
    file's `links`) on this install, as a refusal's problem and hint, or None when it
    is: `Row.unoffered`'s reason (a module absent, or outside the `links` of the
    launch, or a condition), else, for a launcher row of a plain harness, the reason a
    plain launch can't carry it (`compose.plain.not_carried`)."""
    why = row_.unoffered(available, harness, target)
    if why is None and row_.harness is None and plain(harness):
        from .compose import plain as plain_compose

        why = plain_compose.not_carried(str(harness), row_.name, target)
    return why


def offered_on(row_: Row, available: Callable[[str], bool] | None = None,
               harness: str | None = None
               ) -> tuple[tuple[str, ...], tuple[str, str] | None]:
    """The launch targets of `harness` that take the row on this install
    (`Row.taken_on`), and why it is not offered, or None when it is. A row no target
    takes is not offered, for the reason `Row.untaken` gives. A row only some targets
    take is offered on those: a launch on another is refused it once its target is
    settled. For a launcher row of a plain harness, a target whose launch can't carry it
    (`not_offered`) doesn't take it either, and a row no target carries is described by
    the first target that takes it."""
    avail = _available(available)
    linked_on = row_.taken_on(avail, harness)
    if not linked_on:
        return (), row_.untaken(avail, harness)
    taken = tuple(target for target in linked_on
                  if not_offered(row_, avail, harness, target) is None)
    if not taken:
        return (), not_offered(row_, avail, harness, linked_on[0])
    return taken, None


def describe(row_: Row, available: Callable[[str], bool] | None = None,
             harness: str | None = None) -> dict:
    """One row as plain data, for `moxi launcher catalog --json`. `option` is the
    launcher's option for the row, None for an owned row and for `extra_flags`, which
    takes the words after `--`; `offered` is false for an owned row and for one whose
    module is absent or whose condition does not hold here, and `unoffered` says why.
    `requires` is a module's name, or a list of several. With a `harness`, a launcher
    row is described for that harness's launches: one outside the `links` of every
    launch target of it, or one a plain launch can't carry
    (`compose.plain.NOT_CARRIED`), is not offered; `targets` names the launch targets
    that take an offered row when only some of the harness's do (`offered_on`), and is
    None when every one does or the row is not offered. `asks_less` holds the row's
    marks (`marks`), `*` for one that has none; None for a row a preset can't set."""
    targets, why = ((), None) if row_.owned else offered_on(row_, available, harness)
    offered_here = not row_.owned and row_.retired is None and why is None
    return {
        "name": row_.name,
        "harness": row_.harness or LAUNCHER,
        "option": row_.option if row_.settable and row_.name != EXTRA else None,
        "type": row_.type,
        "default": row_.default,
        "doc": row_.doc,
        "values": list(row_.values) if row_.values else None,
        "flag": row_.flag,
        "modes": {mode: " ".join(filter(None, (s.flag, s.value)))
                  for mode, s in row_.modes.items() if s.flag},
        "repeatable": row_.repeatable,
        "optional_value": row_.optional_value,
        "owned": row_.owned,
        "posture": row_.posture,
        "requires": (list(row_.required) if len(row_.required) > 1 else row_.requires),
        "offered": offered_here,
        "unoffered": why[0] if why is not None and row_.retired is None else None,
        "targets": (list(targets) if offered_here
                    and len(targets) < len(launch_targets(harness)) else None),
        "label": row_.label,
        "group": row_.group,
        "danger": list(row_.danger),
        "asks_less": list(marks(row_)) if row_.settable else None,
        "items": row_.items,
        "since": row_.since,
        "look_up": row_.look_up,
    }


# -- helpers --------------------------------------------------------------------------

def _available(available: Callable[[str], bool] | None) -> Callable[[str], bool]:
    if available is not None:
        return available
    from . import slots

    return slots.links


def _str_list(value) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _kind(value) -> str:
    for kind, name in ((bool, "a bool"), (int, "an int"), (float, "a float"),
                       (str, "a string"), (list, "a list"), (dict, "a table")):
        if isinstance(value, kind):
            return name
    return f"a {type(value).__name__}"


def _choices(row_: Row) -> str:
    return f" ({', '.join(map(repr, row_.values))})" if row_.type == "enum" else ""


def _path(name: str, value: str):
    if value == "":
        return None
    expanded = Path(value).expanduser()
    if not expanded.is_absolute():
        raise BadValue(name, f"{name} is the relative path {value!r}",
                       "give an absolute path, or one starting with ~")
    return str(expanded)


def cli_path(text: str) -> str:
    """A path typed at a launch: `~` expanded, a relative one read against this
    process's directory."""
    if text == "":
        return text
    return str(Path(os.path.abspath(Path(text).expanduser())))
