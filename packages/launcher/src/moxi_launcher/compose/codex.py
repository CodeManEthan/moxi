"""The Codex composer: a launch's values in, its argv and stamped environment out.

The mode follows from the target and the links:

| | in this terminal or a slot | headless |
|---|---|---|
| turns absent | `interactive` (`codex`) | `exec` (`codex exec`) |
| turns present | `host` (turns' Codex host) | `host`, with no window |
| a comms identity | `host` (comms' Codex wrapper) | `host`, with the wrapper's headless flags |

Until turns' host can start (its entry installed, with turns' `codex` extra), a launch
with turns runs as one without it (`interactive`, the brief as the opening prompt; a
headless one `exec`) and says so in one warning line. A headless launch under the host
with no identity starts it with `--no-window`; its first turn is the launcher's to send,
as for any host launch, and the deliverer that sends it ends the host once that turn ends
(`first.deliver`), so the run ends as a `codex exec` run does. turns reaches it while it
runs, so a steer goes into its turn. A launch with a comms identity runs comms' Codex wrapper,
which takes the host's flags and execs the host, so it needs the host too. A headless one
gives the wrapper `--headless`, one `--exit` per `headless_exit` value and its first turn
on `--brief`, and is refused where comms' wrapper takes no headless flags
(`Context.comms_headless`).

    interactive  codex [<opening prompt>] -c check_for_update_on_startup=false -C <cwd>
                   [-m M] -s <S> -a <A> [other rows] [extra flags]
    exec         codex exec <prompt> -c check_for_update_on_startup=false -C <cwd>
                   [-m M] -s <S> [--skip-git-repo-check] [other rows] [extra flags]
    host         moxi-turns-codex-host --cwd <cwd> [--model M] --sandbox <S>
                   [--option ...] [--instructions-file F] [extra flags] [--no-window]
    host, comms  moxi comms codex --name N [--scope S] [--director D ...]
                   [--no-policy-directors] [--steered-by WHO] [--lead=NAME]
                   [--comms-tools] [--model M] --sandbox <S> [--option ...]
                   [--instructions-file F]
                   [--headless [--exit W ...] --brief <first turn>]

`--steered-by` and `--lead` are who may steer the session and its lead, and
`--comms-tools` gives it comms' message tools even where its shell can send, where comms'
wrapper takes them (`common.wrapper_words`).

The host runs with its window (a headless launch's without one: `--no-window`, or comms'
wrapper starts it so), and applies turns' launch additions itself; the launcher passes none. A Codex session under the host gets its identity block and launch lines from
the launcher's `start` listener, never on the argv. Without turns, or in `exec` mode, it
gets neither, and a seat with instructions says so in one warning line; the posture line
then goes on the opening prompt's second line.

**The seat's instructions** (`carries_instructions`). Under the host they travel as the
thread's developer instructions, the channel the host's `--instructions-file` fills: the
composer puts them (fleet's text first, for a fleet lead) in the launch's run file
`<runs>/<request id>.codex.md`, which the launch writes before the start, and names it
on the host's line. A launch with a comms name gives the file to comms' wrapper, which
writes its own text first and this file's after it. The launch then records
`instructions_hosted` (`common.INSTRUCTIONS_HOSTED`), and the `start` listener leaves
the instructions out of its row for it. A windowed launch also gives the host the
seat's run file for the window's own clear, which opens a fresh thread. Where comms'
wrapper takes no such file (`Context.comms_codex_instructions` false), a launch with
a comms name passes none, and
its instructions stay in the listener's row. Every compose records the value or takes it
out of the values it was given, so a replay of a stored launch never keeps an earlier
launch's: its instructions are always in exactly one of the two places. A launch with no
instructions passes no file and records nothing.

In `host` mode `add_dir` and `trust_cwd` are `--option` items whose key is a TOML dotted
key: `projects."<cwd>".trust_level` and `sandbox_workspace_write.writable_roots`; and
`search`, which the host has no flag for, is the item `web_search="live"`, after the
`config` items so the row wins over a `web_search` among them. The host reads the key as
TOML does, so the quoted directory stays one part, dots and all, and its quotes come off.
Plain `codex -c` splits a key at every dot and keeps the quotes, which is why the other
modes trust the directory with an inline table instead.

**The folder's trust** is settled on the argv in every mode (`codex_trust`, read into
`Context.codex_trust`): `trusted` for the launch folder with `trust_cwd` on, and with it
off when the user's Codex config gives the folder no level; nothing when it gives one.
The level goes with the `trust_cwd` row's spelling, and the case and the value passed are
recorded as the launch's `trust` value, which the preview shows. The launcher
never writes Codex's config.

comms' wrapper takes its own grammar and nothing past it, so a launch with an identity
passes no extra flags on: it is refused when it has any (`catalog.WrapperFlags`). The
wrapper builds the host's `--cwd` from its own directory, so it gets none and is started
in the launch's directory.

Extra flags go to the command line as given, in every other mode, except a flag or config
override that sets what a posture row sets, which is refused like that row so the posture
check sees every posture: the host's `--permissions PROFILE` (until a permission profile
has a row of its own), Codex's `--dangerously-bypass-approvals-and-sandbox` and
`--approve-for-me` with their hidden aliases `--yolo` and `--not-so-yolo`, and a config override keyed `sandbox_mode` or `approval_policy`,
passed on (`-c`, `--config`, `--option`) or as a `config` item (`catalog.POSTURE_FLAGS`,
`catalog.POSTURE_KEYS`). The host's own `--resume`, `--fork`, `--no-window`,
`--options-file` and `--instructions-file` are refused too (`catalog.HELD_FLAGS`).

**Live web search.** A launch whose command turns live web search on gets one warning,
`LIVE_SEARCH`, read off its flags and passed-on words once they are put together
(`live_search`), never off its prompt: the window's `--search`, or a `web_search`
override of `live` or `indexed` in what the started program reads (`-c` and `--config`
in the window and `codex exec`, `--option` under the host). What a `--profile`, the
user's own Codex config or a feature switch sets is not read.

**Skills kept** (`skills`, `moxi_launcher.skills`). A launch with a `skills` row adds one
`skills.config` override after its `config` items (`-c`, or the host's `--option`) that
switches off, by its `SKILL.md`'s path, every skill the session would see that the row
does not keep. The launch records the override's SHA-256 as `skills_hash`.

**The scratch folder** (`Context.launch_scratch_dir`, `scratch_rows`). Codex builds each tool
shell's environment from its `shell_environment_policy`, so a launch adds one `config`
item after its own and the skills override, `shell_environment_policy.set.
MOXI_LAUNCHER_SCRATCH='<path>'` (a TOML literal string; a basic one for a path holding a
single quote), never a whole table. A policy that is include-only (`include_only`, or an
include in `filters`) still drops it: one in the settings Codex reads for the launch
(`user_config`: the user's `config.toml`, the profile the launch names, and a trusted
project's own `.codex/config.toml` files) or in the launch's own `config` items gives a
warning, and is left as it is; a layer that can't be read gives one too. The folder also goes after the
launch's own `add_dir` entries, except under a `read-only` sandbox, where `codex
--add-dir` exits at once. In host mode that row is `writable_roots`, which replaces the
user's own list: with no `add_dir` asked for, the list those settings give comes first;
a layer of them that can't be read leaves the folder out, with a warning. Nothing of it is
in the launch's values.

The start mark, request id and tracker stamp also go into each tool shell's `set`.
An include-only policy the launcher can read gets those names added for this launch.
A layer the launcher can't read produces a warning about the tracker's switch.

A resume (`Context.resume`, the session id the Codex thread's) is the host's own
`--resume THREAD_ID`, after the rows. Only the host resumes a thread: a resume in another
mode is refused. An explicit resume of a launch with a comms name continues its thread
through comms' wrapper, which takes the same `--resume THREAD_ID` after its own flags; a
comms whose wrapper can't resume a thread (`Context.comms_codex_resume` false) is
refused. A relaunch, a repair and a recycle are not resumes, and start a new thread.

A fork (`Context.fork_of`, the parent's thread id) is the host's own `--fork THREAD_ID`,
after the rows: the host forks that thread into a new one and hosts the new one. Only
the host forks a thread: a fork in another mode is refused.

A headless launch without a name runs under the host wherever turns' host can start, on
Windows too. Only beside a turns that has no `codex_host_refusal` does it stay `exec`
where Python has no Unix sockets (`presets.headless_without_sockets`), with
`HOST_MISSING` as its warning. Where turns gives a reason its Codex host can't start on
this system (`presets.codex_host_refusal`: on Windows, no Unix sockets, a socket path
too long, or a Codex too old), a launch with a comms name is refused before anything
starts, and so is one in a window while turns' codex extra is installed, each with that
reason (`refused`). A headless launch without a name is `exec`, with the reason in its
warning (`refused_warning`), and its resume or fork is refused with it. Without the extra
a window opens plain Codex, as above.

**Keep-warm and recycle on expiry.** `keep_warm` on and `recycle_on_expiry` set need
turns' host, Unix sockets in Python, and no window (`refuse_cache_rows`, OpenCode's rule
with Codex's words): outside host mode nothing asks about the session, where Python has
no Unix sockets (Windows) neither row is taken, whatever turns says, and Codex's window
doesn't show Moxi a half-typed prompt, so Moxi starts no nudge, clear or compact there.
Each is refused (`NotCarried`); one set in `[defaults]` is left out by the resolver,
with a warning, before it gets here. A host launch grants turns `clear` or `compact` as
`recycle_on_expiry` names (`common.commands`).
"""

from __future__ import annotations

import json
import os
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from moxi import harnesses as harness_table
from moxi import modules, terminal

from .. import catalog, codex_trust, skills
from . import common
from .common import Composition, Context, NoBrief, NotYet, PromptFile

HARNESS = "codex"
#: The rows in the order they are composed, per mode.
ORDER = ("update_check",
         "model_auto_compact_token_limit",
         "model_context_window",
         "cwd", "model", "sandbox", "approval", "access_mode", "skip_git_check", "profile",
         "search", "add_dir", "config", "trust_cwd")
HOST_ORDER = ("cwd", "model", "sandbox", "update_check",
              "model_auto_compact_token_limit",
              "model_context_window",
              "add_dir", "config", "search", "trust_cwd")
#: The row whose spelling passes the folder's trust level.
TRUST_ROW = "trust_cwd"
#: The value a Codex launch records its folder's trust under: the case and the level.
TRUST = "trust"
#: The warning a headless launch with turns gets where turns' Codex host can't start.
HOST_MISSING = ("turns' Codex host can't start here (it is not installed, turns lacks "
                "its codex extra, or this system has no Unix sockets for it), so this "
                "headless Codex launch runs as codex exec: turns can't reach it, and no "
                "steer goes into its turn")
#: What a window or named Codex launch can do where turns' Codex host can't start on
#: this system; a launch without a name gives no identity to leave out.
REFUSED_HINT = ("run codex yourself in that folder (codex resume for an earlier "
                "session), or launch headless without an identity, which runs codex exec")
REFUSED_HINT_UNNAMED = ("run codex yourself in that folder (codex resume for an earlier "
                        "session), or launch headless, which runs codex exec")
MODELS_CACHE = "models_cache.json"
#: The warning of a launch whose command turns live web search on (`live_search`).
LIVE_SEARCH = ("live web search is on: Codex searches the web without asking, and "
               "Moxi's guards don't check its searches")
#: The values of Codex's `web_search` that reach the live web.
LIVE_SEARCH_VALUES = frozenset({"indexed", "live"})
#: The flags whose `key=value` override the program started in each mode reads.
OVERRIDE_FLAGS = {"exec": ("-c", "--config"), "host": ("--option",),
                  "interactive": ("-c", "--config")}
_UNSET = object()


def refused(reason: str, *, named: bool) -> NotYet:
    """The refusal of a Codex launch with a comms name (`named`) or in a window, where
    turns gives `reason` why its Codex host can't start on this system."""
    if named:
        return NotYet("identity", "a Codex launch with an identity runs under turns' Codex "
                      f"host, which can't start here: {reason}", REFUSED_HINT)
    return NotYet("target", "a Codex launch in a window runs under turns' Codex host, "
                  f"which can't start here: {reason}", REFUSED_HINT_UNNAMED)


def refused_warning(reason: str) -> str:
    """The warning of a headless Codex launch without a name that runs as `codex exec`
    because turns gives `reason` why its Codex host can't start on this system."""
    return (f"turns' Codex host can't start here: {reason}. Launching codex exec "
            "without turns, so no steer reaches its turn")


def _host_refusal(ctx: Context) -> str | None:
    """turns' reason its Codex host can't start on this system, asked only with turns."""
    if "turns" not in ctx.modules:
        return None
    from ..presets import codex_host_refusal

    return codex_host_refusal()
COMPACTION_LIMIT = 10_000_000
#: How the cache-timer rows' refusal names a Codex launch (`refuse_cache_rows`).
CACHE_WORDS = common.CacheWords(
    launch="a Codex launch", host="turns' Codex host",
    install="install moxi-turns with its codex extra",
    window=("Codex's window doesn't show Moxi a half-typed prompt, so Moxi starts no "
            "nudge, clear or compact there"))


class NotCarried(catalog.Refused):
    """A row set for a Codex launch that its mode, target or system can't carry."""

    code = "not-carried"


def cache_row_problem(row: str, mode: str, target: str) -> tuple[str, str] | None:
    """Why a Codex launch in `mode` on `target` can't take the cache-timer row `row` set,
    or None (`common.cache_row_problem`). Where Python has no Unix sockets (Windows, by
    `presets.unix_sockets`) no launch takes it, whatever turns says of its host."""
    from ..presets import unix_sockets

    return common.cache_row_problem(row, mode=mode, target=target, words=CACHE_WORDS,
                                    sockets=unix_sockets())


def refuse_cache_rows(values: Mapping[str, object], mode: str, target: str) -> None:
    """Refuse (`NotCarried`) `keep_warm` on or `recycle_on_expiry` set where neither can
    act (`cache_row_problem`): where Python has no Unix sockets, outside turns' host, and
    in a window (a terminal or slot target)."""
    for row in common.cache_rows_set(values):
        found = cache_row_problem(row, mode, target)
        if found is not None:
            raise NotCarried(row, *found)


def context_window(model: object, env: Mapping[str, str]) -> int | None:
    """The full context window Codex's models cache gives `model`, or None when the
    launch names no model or the cache cannot give it one."""
    if not model:
        return None
    home = harness_table.own_dir(HARNESS, env)
    assert home is not None
    try:
        parsed = json.loads((home / MODELS_CACHE).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    models = parsed.get("models") if isinstance(parsed, dict) else None
    if not isinstance(models, list):
        return None
    for entry in models:
        if not isinstance(entry, dict) or entry.get("slug") != model:
            continue
        for name in ("max_context_window", "context_window"):
            value = entry.get(name)
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                return value
        return None
    return None


def live_search(words: Sequence[str], mode: str) -> bool:
    """Whether `words`, the flags and passed-on words of a Codex launch in `mode` (never
    its prompt), turn live web search on: the window's `--search`, which wins whatever
    override stands beside it, or else the last `web_search` override the started
    program reads (`OVERRIDE_FLAGS`) with a value in `LIVE_SEARCH_VALUES`. An override
    is `-c key=value`, `-ckey=value`, `-c=key=value`, or a long flag with its value as
    the next word or after `=`. Under `-c` and `--config` the key is the text before the
    first `=`, trimmed; under the host's `--option` it is a TOML dotted key. The value
    is read as TOML, else as the bare text with the quotes around it taken off, as Codex
    and turns' host read it. Reading stops at a `--`."""
    flags = OVERRIDE_FLAGS.get(mode, ())
    found: object = None
    words = [str(word) for word in words]
    i = 0
    while i < len(words):
        word = words[i]
        i += 1
        if word == "--":
            break
        if word == "--search" and mode == "interactive":
            return True
        flag, item = _override(word, flags)
        if flag is None:
            continue
        if item is None:
            if i >= len(words):
                break
            item, i = words[i], i + 1
        value = _web_search(item, dotted=flag == "--option")
        if value is not _UNSET:
            found = value
    return isinstance(found, str) and found in LIVE_SEARCH_VALUES


def _override(word: str, flags: Sequence[str]) -> tuple[str | None, str | None]:
    """The override flag of `flags` that `word` is, and its attached item, if any."""
    for flag in flags:
        if word == flag:
            return flag, None
        if flag.startswith("--"):
            if word.startswith(f"{flag}="):
                return flag, word[len(flag) + 1:]
        elif word.startswith(flag):
            return flag, word[len(flag):].removeprefix("=")
    return None, None


def _web_search(item: str, *, dotted: bool) -> object:
    """The value `item` gives `web_search`, or `_UNSET` when it overrides another key."""
    if dotted:
        at = item.find("=")
        while at != -1 and _dotted_key(item[:at]) is None:
            at = item.find("=", at + 1)
        if at == -1 or _dotted_key(item[:at]) != ["web_search"]:
            return _UNSET
    else:
        at = item.find("=")
        if at == -1 or item[:at].strip() != "web_search":
            return _UNSET
    text = item[at + 1:]
    try:
        return tomllib.loads(f"value = {text}")["value"]
    except tomllib.TOMLDecodeError:
        return text.strip().strip("\"'")


def _dotted_key(key: str) -> list[str] | None:
    """`key`'s parts read as a TOML dotted key, or None when it is not one."""
    if "\n" in key or "\r" in key:
        return None
    try:
        node: object = tomllib.loads(f"{key} = 0")
    except tomllib.TOMLDecodeError:
        return None
    parts: list[str] = []
    while isinstance(node, dict) and len(node) == 1:
        (part, node), = node.items()
        parts.append(part)
    return parts if node == 0 and not isinstance(node, bool) and parts else None


def comms_identity(values: Mapping[str, object], ctx: Context) -> str | None:
    """The launch's comms name, when it has one and comms is installed."""
    identity = values.get("identity")
    return str(identity) if identity and "comms" in ctx.modules else None


def mode(values: Mapping[str, object], ctx: Context) -> tuple[str, tuple[str, ...]]:
    """The launch's mode, and the warning that goes with it, if any; the resolver's mode
    when the context carries it (the resolver gives its own warnings)."""
    if ctx.mode is not None:
        if ctx.mode not in catalog.MODES[HARNESS]:
            raise ValueError(f"codex has no mode {ctx.mode!r}")
        if ctx.mode == "host" and not ctx.host:
            raise ValueError("a Codex launch in host mode needs turns' Codex host")
        return ctx.mode, ()
    identity = comms_identity(values, ctx)
    if (values.get("target") or "terminal") == "headless":
        if identity and not ctx.comms_headless:
            raise NotYet("identity", "a headless Codex launch with an identity needs "
                         "comms' headless wrapper flags, which this comms does not take "
                         "yet", "leave the identity out, or launch in this terminal or a "
                         "slot")
        if not identity:
            from ..presets import headless_without_sockets

            reason = _host_refusal(ctx)
            if reason is not None:
                return "exec", (refused_warning(reason),)
            if "turns" in ctx.modules and ctx.host and not headless_without_sockets():
                return "host", ()
            if "turns" in ctx.modules:
                return "exec", (HOST_MISSING,)
            return "exec", ()
    if identity:
        if not ctx.comms_codex:
            from ..presets import needed

            raise NotYet("identity", "a Codex launch with an identity needs comms' Codex "
                         "wrapper (moxi comms codex), which this comms does not offer",
                         f"install {needed('comms')}, or leave the identity out")
        reason = _host_refusal(ctx)
        if reason is not None:
            raise refused(reason, named=True)
        if "turns" not in ctx.modules or not ctx.host:
            raise NotYet("identity", "a Codex launch with an identity runs under turns' "
                         "Codex host, which can't start here",
                         "install moxi-turns with its codex extra, or leave the identity "
                         "out")
        return "host", ()
    if "turns" in ctx.modules:
        if ctx.host:
            return "host", ()
        reason = _host_refusal(ctx)
        if reason is not None and _extra_installed():
            raise refused(reason, named=False)
        return "interactive", ("turns' Codex host can't start here (it is not "
                               "installed, or turns lacks its codex extra), so this Codex "
                               "launch runs without turns: its brief is the opening "
                               "prompt and the session is not reached by turns",)
    return "interactive", ()


def carries_instructions(values: Mapping[str, object], ctx: Context) -> bool:
    """Whether a Codex launch of `values` gives its seat's instructions to turns' host as
    the thread's developer instructions: it runs in `host` mode, and with a comms name
    comms' wrapper takes the file (`Context.comms_codex_instructions`). False for a
    launch the composer refuses."""
    try:
        mode_, _ = mode(common.with_defaults(HARNESS, values), ctx)
    except (catalog.Refused, ValueError):
        return False
    return _hosts_instructions(mode_, comms_identity(values, ctx), ctx)


def _hosts_instructions(mode_: str, identity: str | None, ctx: Context) -> bool:
    return mode_ == "host" and (not identity or ctx.comms_codex_instructions)


def compose(values: Mapping[str, object], ctx: Context) -> Composition:
    """Compose one Codex launch, reading turns' API for the window clear stamp."""
    values = common.with_defaults(HARNESS, values)
    mode_, warned = mode(values, ctx)
    warnings = list(warned)
    identity = comms_identity(values, ctx)
    if values.get("identity") and not identity:
        warnings.append(f"identity {values['identity']} is ignored: comms is not installed")
    scope = (str(values.get("scope") or "") or None) if identity else None
    cwd = common.cwd_of(values)
    host = mode_ == "host"
    headless = bool(identity) and values.get("target") == "headless"
    windowless = host and not identity and values.get("target") == "headless"

    posture = ctx.posture_of(values) or None
    if ctx.resume:
        _resumable(mode_, identity, ctx)
    if ctx.fork_of and mode_ != "host":
        reason = _host_refusal(ctx)
        if reason is not None:
            raise NotYet("fork", "only turns' Codex host forks a Codex thread, and it "
                         f"can't start here: {reason}", "use codex fork")
        raise NotYet("fork", "only turns' Codex host forks a Codex thread, and this launch "
                     f"runs in {mode_} mode", "install moxi-turns with its codex extra")
    # After the refusals of a launch that can't start at all: their reason comes first.
    refuse_cache_rows(values, mode_, str(values.get("target") or "terminal"))
    text = common.first_turn(ctx.actor, brief=ctx.brief,
                             handoff=values.get("handoff") or None,
                             handoff_text=ctx.handoff_text,
                             posture=None if host else posture,
                             relaunched=ctx.relaunched,
                             handoff_to=values.get("handoff_to") or None)
    prompt, first = (None, text) if host and not headless else (text, None)
    if ((mode_ == "exec" or headless) and prompt is None) or (windowless and first is None):
        raise NoBrief("brief", "a headless launch needs a brief or a handoff to run",
                      "give it --brief, --brief-file or --handoff")
    if not host and ctx.instructions and ctx.instructions.strip():
        warnings.append("this Codex launch can't carry the seat's instructions: a Codex "
                        "seat gets them from turns' Codex host")

    context_window_value = 0
    compaction_limit = 0
    if not ctx.compaction_enabled:
        if ctx.codex_context_window is None:
            compaction_limit = COMPACTION_LIMIT
            model = str(values.get("model") or "<default>")
            warnings.append(f"Codex window not raised: model {model} is not in Codex's "
                            "models cache")
        else:
            context_window_value = ctx.codex_context_window
            compaction_limit = ctx.codex_context_window

    owned = {"cwd": cwd, "update_check": True,
             "model_context_window": context_window_value,
             "model_auto_compact_token_limit": compaction_limit,
             "skip_git_check": bool(values.get("scratch")) and mode_ == "exec"}
    extra = [str(token) for token in values.get(catalog.EXTRA) or ()]
    catalog.refuse_wrapper_flags(HARNESS, identity, extra)
    catalog.refuse_passthrough(HARNESS, extra, mode_,
                               off_posture=bool(values.get("off_posture")))
    fit = catalog.fit(HARNESS, mode_, {**values, **owned}, ctx.chosen)
    not_applied = fit.not_applied
    catalog.refuse_posture_keys(HARNESS, fit.applied.get("config") or (), mode_)

    applied = dict(fit.applied)
    keep = skills.kept_names(values)
    skills_hash = None
    if keep:
        override = skills.codex_config(ctx.skills or (), keep)
        if override is not None:
            applied["config"] = [*(applied.get("config") or ()), override]
        skills_hash = skills.digest(override or "")
    if ctx.launch_scratch_dir:
        warnings += scratch_rows(applied, ctx, mode_, host=host,
                                 read_only=values.get("sandbox") == "read-only")
    trust = ctx.codex_trust
    if trust is not None:
        if trust.level is not None:
            applied[TRUST_ROW] = True
        else:
            applied.pop(TRUST_ROW, None)

    rows = catalog.load(HARNESS).rows
    flags: list[str] = []
    for name in HOST_ORDER if host else ORDER:
        if name in applied and not (identity and name == "cwd"):
            flags += rows[name].tokens(mode_, applied[name], cwd=cwd)
    env = common.stamps(ctx.request_id, turns="turns" in ctx.modules,
                        fork_of=ctx.fork_of,
                        warn_at=str(values.get("warn_at") or "") or None,
                        notes_dir=str(values.get("notes_dir") or "") or None,
                        granted=common.commands(values),
                        options=ctx.options(values))
    passthrough = [] if identity else extra
    file_policy = None if "--ignore-user-config" in passthrough else ctx.codex_config
    mark_items, warning = launch_mark_items(file_policy, mode_, flags + passthrough, env)
    if warning:
        warnings.append(warning)
    mark_flags = rows["config"].tokens(mode_, mark_items, cwd=cwd)
    # Leave pass-through words last unless their config overrides the shell policy.
    if items_policy(override_items(passthrough, mode_)) is None:
        flags += mark_flags
    else:
        end = passthrough.index("--") if "--" in passthrough else len(passthrough)
        passthrough = [*passthrough[:end], *mark_flags, *passthrough[end:]]
    if ctx.resume:
        flags += ["--resume", str(ctx.session_id)]
    if ctx.fork_of:
        flags += ["--fork", str(ctx.fork_of)]
    instructions_file: PromptFile | None = None
    if (_hosts_instructions(mode_, identity, ctx) and ctx.instructions
            and ctx.instructions.strip()):
        instructions_file = PromptFile(
            common.codex_instructions_path(ctx.runs_dir, ctx.request_id),
            ctx.instructions.strip() + "\n")
    told = ([] if instructions_file is None
            else ["--instructions-file", instructions_file.path])

    if identity:
        argv = [ctx.moxi, "comms", HARNESS, "--name", identity]
        if scope:
            argv += ["--scope", scope]
        argv += common.wrapper_words(values, ctx, wrapper=HARNESS)
        argv += flags + told
        if headless:
            argv += common.headless_words(values, str(prompt))
    elif host:
        argv = ([str(ctx.host)] + flags + told + passthrough
                + (["--no-window"] if windowless else []))
    else:
        argv = [HARNESS] + (["exec"] if mode_ == "exec" else []) + (
            [prompt] if prompt is not None else []) + flags + passthrough
    if live_search(flags + extra, mode_):
        warnings.append(LIVE_SEARCH)

    recorded = common.recorded(HARNESS, values, mode_, not_applied)
    # Set or taken out at every compose: a replayed launch's values may hold an earlier
    # launch's, and the listener's row gives the instructions exactly when it is absent.
    recorded.pop(common.INSTRUCTIONS_HOSTED, None)
    if instructions_file is not None:
        recorded[common.INSTRUCTIONS_HOSTED] = True
        if not (headless or windowless):
            turns = modules.load("turns")
            clear_file_env = getattr(turns.api, "CODEX_WINDOW_CLEAR_FILE_ENV", None)
            if turns.ok and clear_file_env:
                env[clear_file_env] = instructions_file.path
    if trust is not None:
        recorded[TRUST] = trust.recorded()
    if skills_hash is not None:
        recorded[skills.DIGEST] = skills_hash
    common.check_sizes(argv, values=recorded, brief=ctx.brief, env=env, prompt=prompt,
                       is_windows=ctx.windows)
    return Composition(harness=HARNESS, mode=mode_,
                       target=str(values.get("target") or "terminal"), argv=tuple(argv),
                       env=env, values=recorded, prompt=prompt, first=first,
                       brief=ctx.brief, instructions_file=instructions_file,
                       not_applied=not_applied, warnings=tuple(warnings),
                       compaction_controlled=not ctx.compaction_enabled,
                       skills_hash=skills_hash)


def _extra_installed() -> bool:
    from ..presets import _codex_extra_installed

    return _codex_extra_installed()


def _resumable(mode_: str, identity: str | None, ctx: Context) -> None:
    """Refuse a Codex resume that turns' host can't make: one with no thread id, one in a
    mode other than `host`, or one with an identity whose comms' Codex wrapper can't
    resume a thread."""
    if not ctx.session_id:
        raise ValueError("a Codex resume needs the thread id it resumes")
    if identity and not ctx.comms_codex_resume:
        raise NotYet("identity", "comms' Codex wrapper here can't resume a thread, so a "
                     "Codex launch with an identity can't be resumed",
                     "upgrade moxi-comms")
    if mode_ != "host":
        reason = _host_refusal(ctx)
        if reason is not None:
            raise NotYet("resume", "only turns' Codex host resumes a Codex thread, and it "
                         f"can't start here: {reason}", "use codex resume")
        raise NotYet("resume", "only turns' Codex host resumes a Codex thread, and this "
                     f"launch runs in {mode_} mode",
                     "install moxi-turns with its codex extra, or use codex resume")


# -- the launch's scratch folder ----------------------------------------------------------

#: The config key Codex builds each tool shell's environment from.
SHELL_POLICY = "shell_environment_policy"
#: The `add_dir` row's host-mode key, which replaces the user's own list.
WRITABLE_ROOTS = ("sandbox_workspace_write", "writable_roots")


@dataclass(frozen=True)
class UserConfig:
    """The Codex settings a launch reads for its scratch folder and launch marks
    (`user_config`): the user's `config.toml` path, the merged `writable_roots` (empty
    when none is set), `problem` when a layer is there and can't be read, `include_only`,
    a line naming an include-only shell environment policy the merged settings set (None
    for none), `include_from`, the layers whose own policy sets it, and `policy`, the
    merged shell environment policy."""

    path: str
    writable_roots: tuple[str, ...] = ()
    problem: str | None = None
    include_only: str | None = None
    include_from: tuple[str, ...] = ()
    policy: object = None


#: The folder of a project's own Codex config, and the markers of a project's root when
#: the settings set no `project_root_markers`.
PROJECT_DIR = ".codex"
ROOT_MARKERS = (".git",)


def profile_file(env: Mapping[str, str], profile: str) -> Path:
    """The file Codex's `--profile <profile>` layers on the user's config."""
    return codex_trust.config_file(env).with_name(f"{profile}.config.toml")


def profiles(env: Mapping[str, str]) -> tuple[str, ...]:
    """The profiles in the Codex home of a session with environment `env`."""
    home = codex_trust.config_file(env).parent
    try:
        names = sorted(entry.name for entry in home.iterdir())
    except OSError:
        return ()
    return tuple(name.removesuffix(".config.toml") for name in names
                 if name.endswith(".config.toml") and name != codex_trust.CONFIG_FILE)


def user_config(env: Mapping[str, str], *, cwd: str | None = None,
                profile: str | None = None) -> UserConfig:
    """Read the settings Codex itself uses for a launch in `cwd` with environment `env`,
    as codex-cli lays them, each later layer winning key by key: the user's
    `config.toml`; the launch's `profile`, `<CODEX_HOME>/<profile>.config.toml`; then each
    `.codex/config.toml` from the project's root (the nearest folder at or above `cwd`
    holding one of `project_root_markers`, `.git` by default, else `cwd`) down to `cwd`,
    each only where those settings trust its folder (`codex_trust.level_of`): for a trust
    the launch passes on its command line Codex reads no project file. A layer that is
    missing adds nothing; one that can't be read or doesn't parse is named in `problem`,
    and the layers after it are still read."""
    base = codex_trust.config_file(env)
    problems: list[str] = []
    layers: list[tuple[str, dict]] = []

    def read(path: Path) -> None:
        try:
            config = tomllib.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            problems.append(f"{path} can't be read: {exc}")
            return
        layers.append((str(path), config))

    read(base)
    if profile:
        read(profile_file(env, profile))
    if cwd:
        known = _merged(config for _, config in layers)
        projects = known.get("projects")
        projects = projects if isinstance(projects, Mapping) else {}
        here = Path(os.path.abspath(cwd))
        for project_dir in _project_dirs(here, known.get("project_root_markers")):
            if codex_trust.level_of(projects, str(project_dir))[0] == codex_trust.TRUSTED:
                read(project_dir / PROJECT_DIR / codex_trust.CONFIG_FILE)
    merged = _merged(config for _, config in layers)
    try:
        policy = _merged_policy(config.get(SHELL_POLICY) for _, config in layers)
    except ValueError as exc:
        problems.append(str(exc))
        policy = {}
    found = include_only(policy)
    where = tuple(path for path, config in layers
                  if include_only(config.get(SHELL_POLICY))) if found else ()
    table = merged.get(WRITABLE_ROOTS[0])
    roots = table.get(WRITABLE_ROOTS[1], []) if isinstance(table, Mapping) else []
    if not isinstance(roots, list) or not all(isinstance(item, str) for item in roots):
        problems.append(f"Codex's settings set {'.'.join(WRITABLE_ROOTS)} to something "
                        "other than a list of paths")
        roots = []
    return UserConfig(str(base), tuple(roots), "; ".join(problems) or None, found, where,
                      policy)


def _merged(configs) -> dict:
    """The tables `configs` merged in order, a later value winning; tables merge key by
    key, any other value (a list too) is replaced whole."""
    out: dict = {}
    for config in configs:
        _merge_into(out, config)
    return out


def _merge_into(into: dict, config: Mapping) -> None:
    for key, value in config.items():
        if isinstance(value, Mapping) and isinstance(into.get(key), dict):
            _merge_into(into[key], value)
        else:
            into[key] = _merged([value]) if isinstance(value, Mapping) else value


def _merged_policy(layers) -> dict:
    """Merge the Codex policy, including replacement of the filter representation."""
    policy: dict = {}
    for layer in layers:
        if layer is None:
            continue
        if not isinstance(layer, Mapping):
            raise ValueError(f"{SHELL_POLICY} must be a table")
        if "filters" in layer:
            if "exclude" in layer or "include_only" in layer:
                raise ValueError("shell policy mixes filters and legacy lists in one layer")
            policy.pop("include_only", None)
            policy.pop("exclude", None)
            previous = policy.get("filters")
            filters = layer["filters"]
            if isinstance(previous, Mapping) and isinstance(filters, Mapping):
                replaced = {name.upper() for name in filters}
                policy["filters"] = {name: value for name, value in previous.items()
                                     if name.upper() not in replaced}
        elif "exclude" in layer or "include_only" in layer:
            policy.pop("filters", None)
        _merge_into(policy, layer)
    return policy


def _project_dirs(cwd: Path, markers: object) -> list[Path]:
    """The folders from the project's root down to `cwd`, root first."""
    names = (tuple(markers) if isinstance(markers, list)
             and all(isinstance(name, str) for name in markers) else ROOT_MARKERS)
    root = cwd
    for candidate in (cwd, *cwd.parents):
        if any(os.path.lexists(candidate / name) for name in names):
            root = candidate
            break
    found = [cwd]
    while found[-1] != root:
        found.append(found[-1].parent)
    return found[::-1]


def include_only(policy: object) -> str | None:
    """What makes Codex's `shell_environment_policy` table `policy` include-only, or None:
    a non-empty `include_only`, or any `filters` entry that includes."""
    if not isinstance(policy, Mapping):
        return None
    found = []
    if policy.get("include_only"):
        found.append("include_only")
    filters = policy.get("filters")
    entries = (list(filters.values()) if isinstance(filters, Mapping)
               else list(filters) if isinstance(filters, list) else [])
    if any(entry == "include" or (isinstance(entry, Mapping)
                                  and ("include" in entry or "include" in entry.values()))
           for entry in entries):
        found.append("an include in filters")
    return " and ".join(found) or None


def items_policy(items: Sequence[object]) -> object:
    """The `shell_environment_policy` table a launch's own `config` items set, as Codex
    reads them in order (a key split at each dot, the value as TOML); items that don't
    read are passed over."""
    config: dict[str, object] = {}
    for item in items:
        key, sep, raw = str(item).partition("=")
        if not sep:
            continue
        parts = [part.strip() for part in key.split(".")]
        try:
            value = tomllib.loads(f"v = {raw}")["v"]
        except tomllib.TOMLDecodeError:
            continue
        node = config
        for part in parts[:-1]:
            inner = node.get(part)
            if not isinstance(inner, dict):
                inner = node[part] = {}
            node = inner
        node[parts[-1]] = value
    return config.get(SHELL_POLICY)


def override_items(words: Sequence[str], mode: str) -> list[str]:
    """The config overrides in the order the started program receives them."""
    items = []
    args = iter(words)
    for word in args:
        if word == "--":
            break
        flag, item = _override(word, OVERRIDE_FLAGS[mode])
        if flag is not None:
            item = next(args, None) if item is None else item
            if item is not None:
                items.append(item)
    return items


def shell_marks(env: Mapping[str, str]) -> dict[str, str]:
    """The marks Tracker uses to place a run, with the core's mark for a Moxi child."""
    marks = terminal.marked({})
    marks[common.REQUEST_ENV] = env[common.REQUEST_ENV]
    if catalog.TRACKER_ACCESS_ENV in env:
        marks[catalog.TRACKER_ACCESS_ENV] = env[catalog.TRACKER_ACCESS_ENV]
    return marks


def acp_config(ctx: Context, env: Mapping[str, str]) -> tuple[str | None, str | None]:
    """The ACP adapter's Codex config with this launch's shell policy additions."""
    raw = (ctx.env or {}).get(ACP_CONFIG_ENV) or "{}"
    try:
        config = json.loads(raw)
    except ValueError:
        config = None
    if not isinstance(config, dict):
        return None, f"{ACP_CONFIG_ENV} cannot be read. {_TRACKER_POLICY_WARNING}"
    own = config.get(SHELL_POLICY, {})
    if not isinstance(own, dict) or not isinstance(own.get("set", {}), dict):
        return None, f"{ACP_CONFIG_ENV}.{SHELL_POLICY} cannot be read. {_TRACKER_POLICY_WARNING}"
    # A Codex ACP launch inside another may inherit that launch's generated config.
    if "set" in own:
        norm = str.upper if ctx.windows else str
        own["set"] = {name: value for name, value in own["set"].items()
                      if norm(name) != catalog.TRACKER_ACCESS_ENV}
    policy, warning = mark_policy(ctx.codex_config, own, shell_marks(env), legacy=True)
    if "include_only" in policy:
        own.pop("filters", None)
    config[SHELL_POLICY] = _merged((own, policy))
    return json.dumps(config, separators=(",", ":")), warning


#: The ACP adapter reads its per-launch config as JSON in this variable.
ACP_CONFIG_ENV = "CODEX_CONFIG"
_TRACKER_POLICY_WARNING = "The tracker's switch may not hold in this session."


def mark_policy(user: UserConfig | None, own_policy: object,
                marks: Mapping[str, str], *, legacy: bool = False) -> tuple[dict, str | None]:
    """The launch's additions to the effective shell policy and any warning."""
    additions: dict = {"set": dict(marks)}
    problem = user.problem if user is not None else None
    if problem is None:
        try:
            policy = _merged_policy((user.policy if user else None, own_policy))
        except ValueError as exc:
            problem = str(exc)
    if problem is None:
        includes = policy.get("include_only", [])
        filters = policy.get("filters", {})
        if (isinstance(filters, Mapping) and isinstance(includes, list)
                and all(isinstance(name, str) for name in includes)
                and all(action in ("include", "exclude") for action in filters.values())):
            if "include" in filters.values():
                if legacy:
                    # The ACP host adds its MCP token exclusions to the legacy list.
                    includes = [name for name, action in filters.items() if action == "include"]
                    additions["exclude"] = [name for name, action in filters.items()
                                             if action == "exclude"]
                else:
                    written = {name.upper(): name for name in filters}
                    additions["filters"] = {
                        written.get(name, name): "include" for name in marks
                    }
            if includes:
                seen = {name.upper() for name in includes}
                additions["include_only"] = [*includes, *(name for name in marks if name not in seen)]
        else:
            problem = "the shell policy has an unreadable include list or filters"
    warning = (f"Codex's {SHELL_POLICY} could not be read completely: {problem}. "
               f"{_TRACKER_POLICY_WARNING}"
               if problem else None)
    return additions, warning


def launch_mark_items(user: UserConfig | None, mode: str, words: Sequence[str],
                      env: Mapping[str, str]) -> tuple[list[str], str | None]:
    """Dotted config overrides for the marks and any entries their include list needs."""
    policy, warning = mark_policy(user, items_policy(override_items(words, mode)), shell_marks(env))
    items = []
    for key, value in policy.items():
        if isinstance(value, Mapping):
            items.extend(f"{SHELL_POLICY}.{key}.{name}={toml_string(item)}"
                         for name, item in value.items())
        else:
            items.append(f"{SHELL_POLICY}.{key}={catalog.toml_literal(value)}")
    return items, warning


def toml_string(text: str) -> str:
    """`text` as a TOML literal string, so a Windows path's backslashes stay as they are;
    a text a literal string can't hold (a single quote, a control character) as a basic
    string with its escapes."""
    if "'" in text or any((ord(ch) < 0x20 and ch != "\t") or ord(ch) == 0x7F for ch in text):
        return catalog.toml_literal(text)
    return f"'{text}'"


def scratch_item(path: str) -> str:
    """The `config` item that sets the scratch variable in every tool shell Codex runs,
    beside whatever the user's own `shell_environment_policy` keeps."""
    from ..scratch import SCRATCH_ENV

    return f"{SHELL_POLICY}.set.{SCRATCH_ENV}={toml_string(path)}"


def scratch_rows(applied: dict[str, object], ctx: Context, mode_: str, *, host: bool,
                 read_only: bool) -> list[str]:
    """Add the launch's scratch folder (`ctx.launch_scratch_dir`) to `applied`: one
    `scratch_item` after its `config` items, and the folder after its `add_dir` entries.
    Under a read-only sandbox `add_dir` gets nothing (`codex --add-dir` there exits at
    once). In host mode the row becomes `writable_roots`, which replaces the user's own:
    with no `add_dir` asked for, the user's list from `config.toml` comes first, and when
    that file can't be read the folder is left out, with a warning. Returns the warnings,
    with one naming an include-only shell environment policy the variable won't pass."""
    path = str(ctx.launch_scratch_dir)
    warnings: list[str] = []
    own_items = list(applied.get("config") or ())
    applied["config"] = [*own_items, scratch_item(path)]
    user = ctx.codex_config
    policies = ([(", ".join(user.include_from) or user.path, user.include_only)]
                if user is not None else [])
    policies.append(("this launch's config items", include_only(items_policy(own_items))))
    if user is not None and user.problem is not None:
        warnings.append(f"whether Codex's {SHELL_POLICY} lets MOXI_LAUNCHER_SCRATCH ({path}) "
                        f"into its tool shells can't be told: {user.problem}")
    for where, found in policies:
        if found:
            warnings.append(f"Codex's {SHELL_POLICY} in {where} sets {found}, so its tool "
                            f"shells don't get MOXI_LAUNCHER_SCRATCH ({path})")
    if read_only or mode_ not in catalog.load(HARNESS).rows["add_dir"].modes:
        return warnings
    given = list(applied.get("add_dir") or ())
    if host and not given:
        if user is not None and user.problem is not None:
            warnings.append(f"the scratch folder {path} is not added to "
                            f"{'.'.join(WRITABLE_ROOTS)}: {user.problem}, and the list "
                            "would replace yours")
            return warnings
        given = list(user.writable_roots) if user is not None else []
    applied["add_dir"] = [*given, path]
    return warnings


__all__ = [
    "CACHE_WORDS",
    "COMPACTION_LIMIT",
    "HARNESS",
    "HOST_MISSING",
    "HOST_ORDER",
    "LIVE_SEARCH",
    "LIVE_SEARCH_VALUES",
    "MODELS_CACHE",
    "ORDER",
    "OVERRIDE_FLAGS",
    "PROJECT_DIR",
    "REFUSED_HINT",
    "REFUSED_HINT_UNNAMED",
    "ROOT_MARKERS",
    "SHELL_POLICY",
    "TRUST",
    "TRUST_ROW",
    "WRITABLE_ROOTS",
    "NotCarried",
    "UserConfig",
    "cache_row_problem",
    "carries_instructions",
    "comms_identity",
    "compose",
    "context_window",
    "include_only",
    "items_policy",
    "live_search",
    "mode",
    "profile_file",
    "profiles",
    "refuse_cache_rows",
    "refused",
    "refused_warning",
    "scratch_item",
    "scratch_rows",
    "toml_string",
    "user_config",
]
