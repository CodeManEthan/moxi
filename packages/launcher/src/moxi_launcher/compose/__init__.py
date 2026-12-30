"""The composers: one launch's resolved values in, its argv and environment out.

`compose(values, ctx)` is pure. It picks the harness's composer (`compose.claude`,
`compose.codex`, `compose.pi`, `compose.opencode`, `compose.plain` for every plain harness
(`catalog.plain`), or `compose.acp` for any launch on the `acp` target), which
works out the launch's mode, applies the modes rule, spells every row the mode takes in
its fixed order, places the opening prompt before every flag, stamps the environment and
refuses what is past a size limit. `values` are the launch's
resolved values by row name, launcher rows and harness rows together; `ctx` (a `Context`)
holds everything else a composer reads.

`context(...)` gathers that `ctx` for one launch: the installed modules, the texts the
launch names (its brief, handoff and instructions files are read here, and the settings
its own `--settings` gives, taken from the resolver that read and judged them), a Codex
or Pi launch's folder trust (`codex_trust`, which reads Codex's config or Pi's
`trust.json`, or `folder_trust`, which reads a plain harness's saved JSON), a Pi fork's
parent session file (`fork.recorded_file`) and full model window
from its models cache, the skills a launch with a `skills` row would see
(`skills.installed`), the handoff
folder, turns' Codex host and OpenCode host, for a Claude launch without comms and for a Pi launch,
turns' launch additions, which write nothing, for a headless Pi launch with turns,
whether turns can serve its endpoint here (`pi_leg`), and for a Grok launch that isn't
over ACP, whether turns' Grok hook judges its calls (`grok_points`) and whether
Grok's trust record leaves folder trust to Grok (`grok_trust`).

A launch on a memory snapshot (`memory_seat`) is planned here, reading only: its seat's
stamps go with the option rows', and it is composed in the seat's folder while its values
keep the live one.

`build(request, resolved)` is the two together, and is what both `preview` and the launch
call, so for one request, its ids given, `preview` shows the argv that runs. It names the
launch's own scratch folder (`scratch.place_of`, under the root the launcher's own
environment gives, never the child's): its queue job's when the request names one
(`scratch_job`), else the launch's. Every composer stamps it as `MOXI_LAUNCHER_SCRATCH`,
and Claude, Codex and Antigravity add it to `add_dir` where the mode takes the row; it is
never in the launch's values, so a replayed row carries no earlier folder. The launch
makes the folder, last, just before its start; composing makes nothing. A replay of a
stored launch (a request whose `replay` is true, `api.ReplayRequest`) comes the same way,
with what it adds: its posture, a resume, the relaunch's header and stamps.
"""

from __future__ import annotations

import contextlib
import dataclasses
import os
import uuid
from collections.abc import Iterable, Mapping
from pathlib import Path
from types import SimpleNamespace

from moxi import modules as moxi_modules
from moxi import paths
from moxi.paths import Layout

from .. import (catalog, codex_trust, first, folder_trust, grok_config, grok_trust, handoffs,
                identity, memory_seat, own_key, presets, scratch, settings, skills, slots,
                start_text, store, writing_rules)
from .. import named_terminal
from . import acp, claude, codex, common, opencode, pi, plain
from .common import (Additions, Composition, Context, NoBrief, NotYet, PromptFile,
                     SettingsFile, TooLong, TurnsAdditions, Unreadable, child_env, first_turn,
                     identity_block, scrub, stamps, write_prompt)

MODULE = "launcher"
#: The optional links a launch may use, as `Context.modules` names them.
LINKS = ("turns", "comms", "slots", "projects", "notes", "usage")
#: The turns interface whose names the launcher calls (launch additions, the ready wait,
#: delivery, the Codex host). An older turns counts as absent.
TURNS_INTERFACE = 2
#: turns' Codex host, its own process.
HOST = presets.CODEX_HOST
#: turns' OpenCode host, its own process.
OPENCODE_HOST = presets.OPENCODE_HOST
#: The harnesses a launch asks turns' launch additions for, without comms.
ADDITIONS = ("claude", "pi")
COMPOSERS = {"claude": claude, "codex": codex, "opencode": opencode, "pi": pi}
#: The fleet interface that gives the launcher its lead's instructions.
FLEET_INSTRUCTIONS_INTERFACE = 2


def compose(values: Mapping[str, object], ctx: Context) -> Composition:
    """Compose one launch with its harness's composer: the general one for a plain
    harness. A launch under a comms wrapper that takes no `--steered-by` and set to
    `steered_by = director` gets that row's warning (`common.steering_warning`); one that
    chose `comms_tools` under a comms wrapper that takes no comms tools gets that row's
    (`common.tools_warning`). A fleet lead gets its text with the seat's instructions
    where the composer carries them separately from the start text. A Codex host
    launch's instructions file holds the seat's instructions alone, so it does not count
    as a file that carries the writing rules: the seat listener's row gives those."""
    harness = values.get("harness") or "claude"
    fleet_warning = None
    if values.get("lead_fleet") is True:
        ctx, fleet_warning = _fleet_instructions(str(harness), values, ctx)
    if values.get("target") == acp.TARGET:
        composition = acp.compose(values, ctx)
    elif catalog.plain(harness):
        composition = plain.compose(values, ctx)
    elif harness not in COMPOSERS:
        if harness in catalog.HARNESSES:
            raise NotYet("harness", f"{harness} runs over ACP only, so it has no "
                         f"{values.get('target')} launch", "launch with --target acp")
        raise ValueError(f"no composer for harness {harness!r}")
    else:
        composition = COMPOSERS[harness].compose(values, ctx)
    for told in (common.steering_warning(values, ctx, composition.argv),
                 common.tools_warning(values, ctx, composition.argv),
                 fleet_warning):
        if told is not None:
            composition = dataclasses.replace(
                composition, warnings=(*composition.warnings, told))
    if not ctx.compaction_enabled and not composition.compaction_controlled:
        warning = f"compaction stays on: {harness} has no per-run control Moxi knows"
        composition = dataclasses.replace(
            composition, warnings=(*composition.warnings, warning))
    if ctx.writing_main is not None:
        carries_file = (composition.prompt_file is not None
                        or (composition.instructions_file is not None
                            and not composition.values.get(common.INSTRUCTIONS_HOSTED)))
        given = carries_file and ctx.writing_body is not None
        composition = dataclasses.replace(
            composition, expects_writing_main=given,
            values={**composition.values, skills.WRITING_GIVEN: given})
    if (values.get("lead_fleet") is True and fleet_warning is None
            and ctx.lead_fleet_stamp == "1"
            and not start_text.reached(composition)):
        warning = ("this launch can't deliver the fleet lead's text. "
                   "`moxi fleet show` prints it")
        composition = dataclasses.replace(
            composition, warnings=(*composition.warnings, warning))
    return composition


def _carries_fleet_instructions(harness: str, values: Mapping[str, object],
                               ctx: Context) -> bool:
    """Whether the launch has an instructions file outside the start text."""
    if values.get("target") == acp.TARGET:
        return harness not in acp.NO_INSTRUCTIONS
    if harness == "opencode":
        if ctx.mode is not None:
            return ctx.mode == "host"
        _, hosted, _ = opencode.mode_of(str(values.get("target") or "terminal"),
                                         identity=opencode.comms_identity(values, ctx),
                                         turns="turns" in ctx.modules,
                                         host_available=bool(ctx.host))
        return hosted
    if harness == codex.HARNESS:
        return codex.carries_instructions(values, ctx)
    return harness in ADDITIONS


def _fleet_instructions(harness: str, values: Mapping[str, object],
                        ctx: Context) -> tuple[Context, str | None]:
    """Join fleet's text ahead of the seat's own. A failed read keeps the start stamp."""
    if not _carries_fleet_instructions(harness, values, ctx):
        return ctx, None
    try:
        found = moxi_modules.load("fleet", interface=FLEET_INSTRUCTIONS_INTERFACE)
        if found.ok and found.api is not None:
            text = found.api.instructions(ctx.env)
            stamp = found.api.LEAD_IN_INSTRUCTIONS
            if isinstance(text, str) and text.strip():
                return dataclasses.replace(
                    ctx, instructions=common.seat_text(text.strip(), ctx.instructions),
                    lead_fleet_stamp=stamp), None
    except Exception:  # noqa: BLE001 -- a fault in fleet cannot stop the launch
        pass
    return ctx, ("fleet couldn't give this launch its instructions. The launch "
                 "will use fleet's start row where it can")


def installed() -> frozenset[str]:
    """The optional links installed here. turns counts only when it offers the interface
    the launcher calls, the first-turn sender's answer (`first.turns_api`), so a launch
    composed with turns is one the sender reaches."""
    found = {name for name in LINKS if name != "turns" and slots.links(name)}
    if first.turns_api(quiet=True) is not None:
        found.add("turns")
    return frozenset(found)


def moxi_command() -> str:
    """The `moxi` command comms' wrappers run under: this environment's own."""
    try:
        return str(paths.script("moxi"))
    except FileNotFoundError:
        return "moxi"


def host_script() -> str | None:
    """turns' Codex host, or None when it can't start here (`presets.codex_host`)."""
    return presets.codex_host()


def opencode_host_script() -> str | None:
    """turns' OpenCode host, or None when it can't start here
    (`presets.opencode_host`)."""
    return presets.opencode_host()


def context(values: Mapping[str, object], *, request_id: str,
            session_id: str | None = None, mode: str | None = None,
            by: str | None = None,
            chosen: Iterable[str] = (), project_key: str | None = None,
            preset_kind: str | None = None, preset_name: str | None = None,
            env: Mapping[str, str] | None = None,
            child_env: Mapping[str, str] | None = None,
            modules: frozenset[str] | None = None, create: bool = False,
            replay: Mapping[str, object] | None = None,
            launch_scratch_dir: str | None = None,
            given: catalog.Settings | None = None,
            seat: memory_seat.Seat | None = None, persons: bool = False,
            lead: str | None = None) -> Context:
    """Gather the context of one launch. `mode` is the resolver's, None to let the
    composer work it out. `create` lets notes make its handoff folder when it is missing
    (a launch); `preview` leaves it alone. The launcher's own handoff folder is never made
    here: a launch makes it with its other files, after its row is written.

    `environ` is the caller's environment; `child_environ` the one the child's is built
    from, which turns' launch additions are asked with (default `environ`; a replay's
    differs). `replay` holds the `Context` fields a replay sets (`posture`, `resume`,
    `fork_of`, `relaunched`, `extra_stamps`); with `handoff_by_path`, the first turn
    gives the hand-off by its path alone (`first.HANDOFF_BY_PATH`). `given` is the launch's settings as its
    resolver read them, which are read here only when it did not. A harness whose catalog names its `links`
    sees only those of the installed modules: the links of the launch's target
    (`catalog.linked`), `terminal` when `values` name none. `launch_scratch_dir` is the
    launch's own scratch folder, which the composers stamp and add to `add_dir`; nothing
    here makes it. A Codex launch reads its settings to place the scratch folder and
    carry its marks to tool shells (`codex.user_config`). `seat` is the launch's memory
    snapshot seat as already planned, None to plan it here; a seat whose main session is
    a copy of a cut session (`copy_of`) makes the launch a resume of the copy, or, before
    the copy is made, of the session it copies. `persons` says that a person started the
    launch (`seat_names.is_persons_launch`): an ACP launch whose values carry the
    `mode_from_defaults` mark then takes its mode row unchosen (`Context.acp_saved_mode`),
    and at the row's loosest value it skips the files check and tells the host
    `--off-posture`, since no file can make the harness ask less. `lead` is the launch's
    lead as the launch found it (`lead.find`), which a launch with a comms name passes
    on (`Context.lead`); this looks for none."""
    env = dict(os.environ if env is None else env)
    child = env if child_env is None else dict(child_env)
    launch_env = common.launch_env(values, child)
    links = installed() if modules is None else frozenset(modules)
    harness = values.get("harness") or "claude"
    own = catalog.linked(harness, values.get("target") or "terminal")
    if own is not None:
        links = links & frozenset(own)
    who = by if by is not None else first.actor(launch_env)
    if seat is None:
        seat = memory_seat.plan(values, request_id=request_id, env=env, links=links,
                                harness=str(harness),
                                resume=bool((replay or {}).get("resume")),
                                fork=bool((replay or {}).get("fork_of")))
    if seat is not None and seat.sandboxed:
        common.refuse_sandbox(str(harness), {**env, **launch_env})
    if seat is not None and seat.copy_of:
        session_id = seat.copy_id or seat.copy_of
        replay = {**(replay or {}), "resume": True}

    brief = values.get("brief") or _read("brief_file", values.get("brief_file"))
    replay = dict(replay or {})
    if replay.pop("handoff_by_path", False) and values.get("handoff"):
        # The launch with the hand-off's text was past a size limit: give its path.
        handoff_text = first.HANDOFF_BY_PATH.format(path=values["handoff"])
    else:
        handoff_text = _read("handoff", values.get("handoff"))
    instructions = values.get("instructions") or _read(
        "instructions_file", values.get("instructions_file"))
    writing_main = None
    writing_text = None
    writing_pages = ()
    writing_invalid_places = ()
    writing_drafts_dir = None
    if name := values.get(skills.WRITING_ROW):
        if catalog.plain(harness) or harness == "copilot":
            target = values.get("target") or "terminal"
            if target != acp.TARGET and not values.get("identity"):
                target = None
            why = plain.not_carried(harness, skills.WRITING_ROW, target)
            if why is not None:
                raise plain.NotCarried(skills.WRITING_ROW, *why)
        writing_main = skills.writing_main(str(name), harness, str(values.get("cwd") or ""),
                                           launch_env, skills.added_dirs(values))
        if writing_main is None:
            raise Unreadable(skills.WRITING_ROW, f"writing skill {name!r} can't be found",
                             "give the name of an installed skill or the path of its folder")
        writing_text = _read(skills.WRITING_ROW, writing_main)
        writing_pages, writing_invalid_places = skills.writing_pages(writing_main.parent)
        if seat is not None:
            notes = moxi_modules.load("notes", interface=memory_seat.NOTES_INTERFACE)
            name = getattr(notes.api, "NOTES_DIR_ENV", None)
            notes_path = seat.stamps.get(name) if name else None
            notes_dir = Path(notes_path) if notes_path else None
        else:
            notes_dir = handoffs.notes_home(str(values.get("cwd") or ""),
                                            notes_dir=values.get("notes_dir") or None)
        if notes_dir is not None:
            writing_drafts_dir = notes_dir / "drafts"

    compaction_enabled = bool(settings.current()["compaction.enabled"])
    # Read only for a launch set to relaunch, the one launch it changes.
    relaunch_after_update = (values.get("recycle_at_limit") != "relaunch"
                             or bool(settings.current()["relaunch.after_update"]))
    keeps = harness in skills.HARNESSES and bool(skills.kept_names(values))
    listing = (skills.installed(harness, str(values.get("cwd") or ""), launch_env,
                                skills.added_dirs(values) if harness == "claude" else ())
               if keeps else None)
    defaults = common.with_defaults(harness, values)
    cat = catalog.load(str(harness))
    plain_trust = None
    trusted_workspaces: tuple[str, ...] = ()
    saved_settings: Mapping[str, object] = {}
    git_dirs = None
    git_line = None
    trust_slot = (catalog.plain(harness) and cat.trust is not None
                  and defaults.get("target") == "slot" and bool(values.get("cwd")))
    if trust_slot:
        assert cat.trust is not None
        plain_trust, trusted_workspaces, saved_settings = folder_trust.settle(
            str(values["cwd"]), launch_env, cat.trust)
        if cat.trust.git is not None:
            git_dirs, git_line = folder_trust.git_dirs(str(values["cwd"]))

    user_settings = None
    if given is None and (harness in catalog.POSTURE_SETTINGS or trust_slot):
        given = catalog.read_settings(str(harness), values,
                                      cwd=str(values.get("cwd") or "."))
    if given is not None:
        try:
            user_settings = common.settings_content(given)
        except Unreadable as exc:
            if not trust_slot:
                raise
            raise folder_trust.TrustUnsettled(
                "settings", f"your settings value can't be read as a JSON object "
                f"({exc.problem}), so the launcher can't add this folder's trust to "
                "it", "fix the value, or launch agy in a terminal") from exc

    trust = None
    if harness == "codex" and values.get("cwd"):
        trust = codex_trust.settle(
            str(values["cwd"]), launch_env,
            trust_cwd=bool(defaults.get("trust_cwd")))
    pi_trust = None
    pi_fork_file = None
    if harness == "pi":
        if values.get("cwd"):
            pi_trust = codex_trust.settle_pi(str(values["cwd"]), launch_env,
                                             trust_cwd=bool(defaults.get("trust_cwd")))
        fork_of = (replay or {}).get("fork_of")
        if fork_of and not (replay or {}).get("resume"):
            from ..fork import recorded_file

            pi_fork_file = recorded_file(str(fork_of))
    codex_config = None
    if harness == "codex":
        # A seat's Codex starts in the clone, so it never reads the live folder's own config.
        profile = (values.get("profile") if mode != "host" and values.get("target") != acp.TARGET
                   else None)
        codex_config = codex.user_config(
            launch_env, cwd=(values.get("cwd") or None) if seat is None else None,
            profile=profile or None)
    codex_context_window = None
    if harness == "codex" and not compaction_enabled:
        codex_context_window = codex.context_window(values.get("model"), launch_env)

    comms = bool(values.get("identity")) and "comms" in links
    comms_api = presets.comms_api() if comms else None
    if named_terminal.runs_named(harness, defaults):
        named_terminal.refuse(str(harness), defaults, launch_env, comms=comms_api,
                              has_comms=comms)
    codex_comms = harness == "codex" and comms
    key = handoffs.key_of_row(SimpleNamespace(
        identity=values.get("identity") if comms else None, preset_kind=preset_kind,
        preset_name=preset_name, project_key=project_key))
    handoff_dir = None
    if key and values.get("cwd"):
        with contextlib.suppress(handoffs.NoNotesDir):
            handoff_dir = str(handoffs.handoff_dir(str(values["cwd"]),
                                                   notes_dir=values.get("notes_dir") or None,
                                                   env=launch_env, create=create,
                                                   create_own=False))

    role_found = None
    if values.get("agent"):
        role_found = str(values["agent"]) in presets.roles(
            harness, cwd=values.get("cwd") or None, env=launch_env)
    host = (host_script() if harness == "codex"
            else opencode_host_script() if harness == "opencode" else None)
    acp_launch = values.get("target") == acp.TARGET
    acp_warnings: tuple[str, ...] = ()
    acp_saved = (acp_launch and persons
                 and values.get(presets.MODE_FROM_DEFAULTS) is True)
    saved_loosest = acp_saved and acp.is_loosest(str(harness), values)
    if acp_launch:
        presets.acp_command(harness, launch_env)
        # Read here and not with the posture rows, so a resume or a relaunch, which keeps
        # its stored values, is checked against the files as they are now.
        acp_cwd = str(values.get("cwd") or os.getcwd())
        if not values.get("off_posture") and not saved_loosest:
            presets.check_posture_files(harness, acp_cwd, launch_env)
        acp_warnings = presets.check_acp_guards(harness, acp_cwd, launch_env)
    additions = None
    if harness in ADDITIONS and "turns" in links and not comms and not acp_launch:
        granted = common.commands(values)
        base = {**scrub(launch_env, moxi_modules.session_env()),
                **stamps(request_id, turns=True, granted=granted)}
        additions = launch_additions(cwd=str(values.get("cwd") or ""), env=base,
                                     session_id=session_id, granted=granted,
                                     harness=harness)
    pi_leg = None
    if harness == "pi" and "turns" in links and values.get("target") == "headless":
        pi_leg = pi_leg_available()
    grok_guards = None
    grok_hold = None
    grok_overlay = None
    if harness == "grok" and not acp_launch:
        # Grok's links leave turns out, so turns is asked whatever they say.
        grok_env = scrub(launch_env, moxi_modules.session_env())
        grok_guards = grok_points(grok_env)
        grok_hold = grok_trust.hold_line(
            str(seat.seat_dir if seat is not None else values.get("cwd") or ""), grok_env)
        if grok_hold is None and catalog.load(harness).trust_env:
            grok_overlay = grok_config.read(grok_env)

    return Context(request_id=request_id, session_id=session_id, mode=mode, actor=who,
                   modules=links, chosen=frozenset(chosen), project_key=project_key,
                   preset_kind=preset_kind, preset_name=preset_name,
                   brief=str(brief) if brief else None,
                   handoff_text=handoff_text,
                   instructions=str(instructions) if instructions else None,
                   writing_main=writing_main, writing_text=writing_text,
                   writing_pages=writing_pages, writing_invalid_places=writing_invalid_places,
                   writing_drafts_dir=writing_drafts_dir,
                   handoff_dir=handoff_dir, role_found=role_found, additions=additions,
                   settings=given, user_settings=user_settings,
                   compaction_enabled=compaction_enabled,
                   relaunch_after_update=relaunch_after_update,
                   own_key=own_key.kept(harness, launch_env),
                   codex_context_window=codex_context_window, codex_trust=trust,
                   pi_trust=pi_trust, pi_fork_file=pi_fork_file,
                   plain_trust=plain_trust, trusted_workspaces=trusted_workspaces,
                   saved_settings=saved_settings, git_dirs=git_dirs,
                   git_line=git_line,
                   runs_dir=str(Layout(MODULE).state_dir(launch_env) / "runs"),
                   skills=listing,
                   skills_dir=str(Layout(MODULE).state_dir(launch_env) / skills.SETTINGS_DIR),
                   moxi=moxi_command(), host=host,
                   acp_host=presets.acp_host() if acp_launch else None,
                   acp_off_posture=(acp_launch
                                    and (bool(values.get("off_posture")) or saved_loosest)
                                    and presets.acp_takes_off_posture(harness)),
                   acp_saved_mode=acp_saved,
                   acp_needs_guards=acp_launch and values.get("needs_guards") is True,
                   acp_warnings=acp_warnings,
                   comms_wrapper=comms and presets.comms_wrapper(harness, comms_api),
                   comms_codex=codex_comms and presets.comms_codex(),
                   comms_codex_resume=(codex_comms and bool((replay or {}).get("resume"))
                                       and presets.comms_codex_resume()),
                   comms_codex_instructions=(codex_comms
                                             and presets.comms_codex_instructions()),
                   comms_headless=comms and harness in presets.comms_headless(comms_api),
                   comms_has_policy=comms and presets.comms_has_policy(comms_api),
                   comms_steered_by=(presets.comms_steered_by(comms_api) if comms
                                     else frozenset()),
                   lead=lead if comms else None,
                   comms_tools_wrappers=(presets.comms_tools_wrappers(comms_api) if comms
                                         else frozenset()),
                   comms_acp=(presets.comms_acp_flags(comms_api)
                              if comms and acp_launch else None),
                   launch_scratch_dir=launch_scratch_dir, codex_config=codex_config,
                   pi_leg=pi_leg, grok_points=grok_guards, grok_trust_hold=grok_hold,
                   grok_overlay=grok_overlay, seat=seat, env=launch_env,
                   **dict(replay or {}))


def pi_leg_available() -> bool:
    """Whether turns can serve a Pi run's endpoint here: turns' own answer
    (`pi_leg_available()`), false from a turns that can't be reached or does not offer
    it, so a headless Pi launch is never taken as guarded when turns can't say it is."""
    api = first.turns_api(quiet=True)
    available = getattr(api, "pi_leg_available", None) if api is not None else None
    return bool(available()) if callable(available) else False


def grok_points(env: Mapping[str, str]) -> dict[str, object]:
    """turns' answer to whether its hook judges a Grok launch's calls, asked with `env`,
    the environment the launch gives Grok (`turns.grok_points`): `{"pre", "after",
    "reason"}`. With no turns that can be used, a turns too old to say, or one that fails
    to answer, `pre` is false and `reason` says so. Never raises: a launch is never refused
    for the answer."""
    def off(reason: str) -> dict[str, object]:
        return {"pre": False, "after": False, "reason": reason}

    try:
        api = first.turns_api(quiet=True)
    except Exception as exc:  # noqa: BLE001 - a turns that fails to load is no answer
        return off(f"turns can't be used here ({exc})")
    if api is None:
        return off("turns is not installed here, or can't be used")
    read = getattr(api, "grok_points", None)
    if not callable(read):
        return off("this turns is too old to say whether its Grok hook is in place")
    try:
        answer = read(env)
    except Exception as exc:  # noqa: BLE001 - turns' failure is no answer
        return off(f"turns couldn't say whether its Grok hook is in place ({exc})")
    if not isinstance(answer, Mapping):
        return off("turns gave no answer on its Grok hook")
    return {"pre": bool(answer.get("pre")), "after": bool(answer.get("after")),
            "reason": str(answer.get("reason") or "")}


def launch_additions(*, cwd: str, env: Mapping[str, str], session_id: str | None,
                     granted: Iterable[str] = common.COMMANDS,
                     harness: str = "claude") -> Additions:
    """turns' launch additions for a `harness` launch (Claude without comms, or Pi),
    asked once, with the commands the launch grants (`common.commands`), which turns renders into its own
    `MOXI_TURNS_COMMANDS`. turns'
    own error, or its `ValueError` for a harness or command it does not know, is a
    `TurnsAdditions` refusal, so `preview` and the launch say it in one line."""
    api = first.turns_api(quiet=True)
    call = getattr(api, "launch_additions", None) if api is not None else None
    if call is None:
        raise RuntimeError("turns' launch additions can't be read: "
                           + ("turns is not reachable" if api is None
                              else "its API has no launch_additions"))
    turns_error = getattr(api, "TurnsError", None)
    caught = (ValueError,) + ((turns_error,) if isinstance(turns_error, type)
                              and issubclass(turns_error, BaseException) else ())
    try:
        got = call(harness, cwd=cwd, env=dict(env), session_id=session_id,
                   commands=tuple(granted))
    except caught as exc:
        raise TurnsAdditions(None, f"turns could not give this launch its additions: "
                                   f"{exc}", "moxi doctor shows what is wrong with turns"
                             ) from exc
    return Additions(argv=tuple(str(word) for word in got.argv),
                     env={str(k): str(v) for k, v in dict(got.env).items()},
                     notes=tuple(str(note) for note in (got.notes or ())))


def build(request, resolved, *, env: Mapping[str, str] | None = None,
          child_env: Mapping[str, str] | None = None,
          modules: frozenset[str] | None = None, create: bool = False,
          fork_of_name: str | None = None,
          seat: memory_seat.Seat | None = None,
          lead: str | None = None) -> Composition:
    """Compose the launch `request` asks for, from its `resolved` values
    (`presets.resolve`'s `Resolved`). `fork_of_name` is the comms name the session a
    fresh fork forks ran as (`identity.shown`'s form), read from that session's
    launch row; a replay fork reads it from its own row. `lead` is the launch's lead
    (`lead.find`), which `preview` and the launch find once and pass here alike.

    `request` gives `request_id`, `session_id` and `actor`, each read as None when it is
    missing (an id is then minted, the actor read from the environment). A scratch launch
    works in `common.scratch_dir(name)`, named by the launch's session name (folded to
    lowercase letters, digits and dashes), which the launch makes; this only names it.
    It raises `presets.ScratchNotes` when notes would give that folder a notes home.
    `preview` and the launch both come here, so the same request, its ids given, composes
    the same argv.

    A replay (`request.replay` true) keeps the stored launch's directory, a scratch one
    too, where a resumed session's transcript is found; its session id is the one it
    resumes when `request.resume_of` is set. It gives the launch lines their `posture`,
    and a relaunch with a handoff (`relaunch_of` and `handoff` set) the relaunch's header
    and, with `run`, the `RELAUNCH_ENV` stamp. A fork (`fork_of` set) names the session
    it forks to its composer, and carries its `stamps` with the launch's own; a child
    fork carries its mark's stamps too (`api.ChildMark`).

    A seat launch whose main session is a copy of a cut session (`memory_snapshot_session`)
    composes as the resume of that session, refused when its composer can't resume one.
    Nothing is copied here: a launch makes the copy (`memory_seat.copy_session`) and
    composes again with `seat`, the seat that names it, as the resume of the copy.

    The names the launch's project leaves out (`start_text.project_off`), as the
    resolution carries them or else read now, as a replay has them, go in the values under
    `start_text.PROJECT_ROW`, in place of any the stored values hold. A launch whose
    `start_text_off` names a text that can't be left out carries a warning for it
    (`start_text.warnings`), last, after the line that says the project's list can't be
    read.
    """
    values = dict(resolved.values)
    children = tuple(getattr(resolved, "children", ()) or ())
    if children:
        values["children"] = [child.as_json() for child in children]
    request_id = getattr(request, "request_id", None) or str(uuid.uuid4())
    session_id = getattr(request, "session_id", None)
    replay = _replay(request)
    if ((values.get("harness") or "claude") in store.MINTED and not session_id
            and values.get("target") != acp.TARGET):
        session_id = str(uuid.uuid4())
    if replay is None and (getattr(resolved, "scratch", False)
                           or (values.get("scratch") and not values.get("cwd"))):
        values["cwd"] = str(common.scratch_dir(str(values.get("name") or "")))
        home = handoffs.notes_home(values["cwd"])
        if home is not None:
            root = common.scratch_root()
            raise presets.ScratchNotes(
                "scratch", f"the scratch folder {values['cwd']} resolves to a notes home "
                           f"({home}), and a scratch launch keeps nothing",
                f"keep notes out of {root} (moxi config set notes exclude --add {root}), "
                "or launch in a folder of your own")
    if hasattr(resolved, "off_posture"):
        values["off_posture"] = bool(resolved.off_posture)
    if getattr(resolved, "needs_guards", False):
        values["needs_guards"] = True
    if getattr(resolved, "mode_from_defaults", False):
        values[presets.MODE_FROM_DEFAULTS] = True
    project_off = _project_off(resolved)
    values.pop(start_text.PROJECT_ROW, None)
    if project_off.names or project_off.passed:
        values[start_text.PROJECT_ROW] = [*project_off.names, *project_off.passed]
    launch_scratch_dir = str(scratch.place_of(request_id, getattr(request, "scratch_job", None), env))
    asked = dict(request_id=request_id, mode=getattr(resolved, "mode", None),
                 by=getattr(request, "actor", None),
                 chosen=getattr(resolved, "chosen", ()),
                 project_key=getattr(resolved, "project_key", None),
                 preset_kind=getattr(resolved, "preset_kind", None),
                 preset_name=getattr(resolved, "preset_name", None),
                 env=env, child_env=child_env, modules=modules,
                 create=create, replay=_with_fork_name(
                     replay if replay is not None else _stamped(request), fork_of_name),
                 launch_scratch_dir=launch_scratch_dir,
                 given=getattr(resolved, "settings", None),
                 persons=bool(getattr(resolved, "persons_launch", False)),
                 lead=lead)
    ctx = context(values, session_id=session_id, seat=seat, **asked)
    if ctx.seat is None:
        composition = compose(values, ctx)
    elif ctx.seat.copy_of and ctx.seat.copy_id is None:
        composition = _resuming(values, ctx, session_id)
    else:
        composition = _on_seat(values, ctx)
    if ctx.writing_main is not None and composition.harness == "codex" \
            and composition.mode == "host":
        composition = _codex_writing_start(composition, ctx, env)
    told = (*_writing_warnings(composition, ctx),
            *((project_off.warning,) if project_off.warning else ()),
            *start_text.warnings(composition.values, env=env))
    if not told:
        return composition
    return dataclasses.replace(composition, warnings=(*composition.warnings, *told))


def _project_off(resolved) -> start_text.ProjectOff:
    """What the launch's project leaves out: as the resolution carries it, else read now
    for its project key (`start_text.project_off`), as a resume or a relaunch has it."""
    found = getattr(resolved, "project_off", None)
    if isinstance(found, start_text.ProjectOff):
        return found
    return start_text.project_off(getattr(resolved, "project_key", None))


def _writing_warnings(composition: Composition, ctx: Context) -> list[str]:
    """What this launch can give the writer and which places lack a page."""
    main = ctx.writing_main
    if main is None:
        return []
    prefix = "writes in my name: "
    harness = composition.harness
    over_acp = composition.target == acp.TARGET
    warnings = []
    if not composition.expects_writing_main:
        if harness in ("codex", "opencode") and not over_acp and composition.mode != "host":
            reason = "this launch would need turns' host to give the main page at startup"
        elif ctx.writing_body is not None:
            reason = "the main page doesn't fit in this launch's start text"
        elif len(ctx.writing_text or "") > skills.WRITING_MAIN_CHARS:
            reason = f"the main page exceeds {skills.WRITING_MAIN_CHARS:,} characters"
        else:
            reason = "the main page is empty"
        warnings.append(f"{prefix}{reason}. The agent must read {main} before writing.")
    if composition.start_plan is not None:
        other_chars = sum(entry.share for entry in composition.start_plan.entries
                          if entry.name != MODULE)
        warnings.append(f"{prefix}Codex has {other_chars:,} characters for other start entries.")
    stop_limit = None
    if not over_acp and harness in ("grok", "muse"):
        stop_limit = f"{harness} in a terminal can use writing rules at startup only."
    elif not over_acp and harness == "pi" and ctx.windows and composition.mode == "interactive":
        stop_limit = "Pi in a window on Windows can use writing rules at startup only."
    elif "turns" not in ctx.modules or not moxi_modules.available("sessions"):
        stop_limit = "The stop needs turns and sessions."
    if stop_limit:
        delivery = "; it only gets the main page" if composition.expects_writing_main else ""
        warnings.append(f"{prefix}this launch can't stop the agent{delivery}. {stop_limit}")
    warnings.extend(f"{prefix}can't read the place line in {path}" for path in ctx.writing_invalid_places)
    uncovered = writing_rules.uncovered_drafts(ctx.writing_drafts_dir, ctx.writing_pages)
    if uncovered:
        warnings.append(f"{prefix}no page covers {', '.join(uncovered)}")
    return warnings


def _codex_writing_start(composition: Composition, ctx: Context,
                         env: Mapping[str, str] | None) -> Composition:
    """Plan the Codex start before launch. The listener decides again at each start."""
    from .. import listen_codex, start_preview

    values = composition.values
    row = SimpleNamespace(target=composition.target, cwd=values["cwd"],
                          project_key=ctx.project_key, identity=values.get("identity"),
                          scope=values.get("scope"), posture=ctx.posture_of(values),
                          values=values)
    seat = listen_codex.held_text(
        row, session_id=ctx.session_id or start_preview.NO_SESSION_ID,
        handoff_dir_of=lambda _: ctx.handoff_dir, warn=False)
    answer = listen_codex.writing_answer(seat, ctx.writing_main, ctx.writing_text,
                                         ctx.writing_pages, ctx.writing_drafts_dir, values, env)
    return dataclasses.replace(composition, start_plan=answer.plan, writing_start=answer.text,
                               keeps_writing_start=answer.kept, expects_writing_main=answer.given)


def _resuming(values: dict[str, object], ctx: Context,
              session_id: str | None) -> Composition:
    """A seat launch composed as the resume of the session its main session copies, or
    the refusal of a harness whose composer can't resume a session here: the composer's
    own refusal when the launch can't be composed without the resume either."""
    try:
        return _on_seat(dict(values), ctx)
    except (catalog.Refused, ValueError) as exc:
        words = getattr(exc, "problem", None) or str(exc)
        _on_seat(dict(values), dataclasses.replace(ctx, resume=False, session_id=session_id))
        harness = values.get("harness") or "claude"
        raise memory_seat.SeatRefused(
            memory_seat.SESSION_ROW,
            f"the launcher can't resume a {harness} session here ({words}), so the main "
            "session can't start as a copy of a cut session",
            f"leave {memory_seat.SESSION_ROW} out") from None


def _on_seat(values: dict[str, object], ctx: Context) -> Composition:
    """Compose a launch on a memory snapshot: told of the seat's folder, where it starts,
    its values keeping the live folder and the snapshot's name (taken from the caller's
    seat when the launch names none), so a relaunch, a replay or a fork makes a new run
    from them. The guard's line, when it has one, goes with the composer's warnings, and
    so does the line of a main session started as a copy of a cut session."""
    seat = ctx.seat
    live = values["cwd"]
    values[memory_seat.ROW] = seat.name
    composition = compose({**values, "cwd": seat.seat_dir}, ctx)
    warnings = composition.warnings + ((seat.warning,) if seat.warning else ())
    if seat.copy_of:
        warnings += (memory_seat.copy_line(seat),)
    return dataclasses.replace(composition, seat=seat, warnings=warnings,
                               values={**composition.values, "cwd": live})


def _with_fork_name(fields: dict[str, object] | None, name: str | None
                    ) -> dict[str, object] | None:
    """`fields` with `fork_of_name` set to `name` when they make a fork that names none."""
    if fields is None or not fields.get("fork_of") or not name or fields.get("fork_of_name"):
        return fields
    return {**fields, "fork_of_name": name}


def _replay(request) -> dict[str, object] | None:
    """The `Context` fields a replay request sets, or None for a request that is not one."""
    if not getattr(request, "replay", False):
        return None
    handoff = getattr(request, "handoff", None)
    relaunched = bool(getattr(request, "relaunch_of", None) and handoff)
    run = getattr(request, "run", None)
    stamped = {common.RELAUNCH_ENV: str(run)} if relaunched and run else {}
    stamped.update({str(k): str(v) for k, v in (getattr(request, "stamps", None) or {}).items()})
    child = getattr(request, "child", None)
    if child is not None:
        stamped.update({str(k): str(v) for k, v in dict(child.stamps).items()})
    return {"posture": getattr(request, "posture", None),
            "resume": bool(getattr(request, "resume_of", None)),
            "fork_of": getattr(request, "fork_of", None) or None,
            "fork_of_name": (identity.shown(request.row.identity,
                                            request.row.scope or None)
                             if getattr(request, "fork_of", None) and request.row.identity
                             else None),
            "relaunched": relaunched, "extra_stamps": stamped,
            "stable_prefix": request.row.values.get("stable_prefix") is True}


def _stamped(request) -> dict[str, object] | None:
    """The `Context` fields a fresh request sets: its `stamps`, a fresh child launch's
    mark's stamps (`api.ChildMark`), its reuse and prompt-layout fields, and a queued
    run's mark, hand-off words, stop file, job id and whether its hand-off is given by its path
    (`handoff_by_path`), or None when it gives none of them."""
    stamped = {str(k): str(v) for k, v in dict(getattr(request, "stamps", None) or {}).items()}
    child = getattr(request, "child", None)
    if child is not None:
        stamped.update({str(k): str(v) for k, v in dict(child.stamps).items()})
    reuse = getattr(request, "reuse", None)
    if (not stamped and reuse is None and not getattr(request, "stable_prefix", False)
            and not getattr(request, "context_handoff", None)
            and not getattr(request, "handoff_by_path", False)
            and not getattr(request, "queue_stop", None)
            and not getattr(request, "queue_job", None)
            and not getattr(request, "queued", False)
            and not getattr(request, "queue_dirs", None)
            and not getattr(request, "queue_dirs_line", None)):
        return None
    out: dict[str, object] = {"extra_stamps": stamped}
    if reuse is not None:
        out["resume"] = reuse.kind == "resume"
        out["fork_of"] = reuse.session_id if reuse.kind == "fork" else None
    out["stable_prefix"] = bool(getattr(request, "stable_prefix", False))
    out["context_handoff"] = getattr(request, "context_handoff", None)
    if getattr(request, "handoff_by_path", False):
        out["handoff_by_path"] = True
    out["queue_stop"] = getattr(request, "queue_stop", None)
    out["queue_job"] = getattr(request, "queue_job", None)
    out["queued"] = bool(getattr(request, "queued", False))
    out["queue_dirs"] = tuple(getattr(request, "queue_dirs", None) or ())
    out["queue_dirs_line"] = getattr(request, "queue_dirs_line", None)
    return out


def _read(row: str, name: object) -> str | None:
    if not name:
        return None
    path = Path(str(name)).expanduser()
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise Unreadable(row, f"{row} {path} can't be read: {exc}",
                         f"fix the path, or leave {row} out") from exc


__all__ = ["ADDITIONS", "COMPOSERS", "HOST", "LINKS", "OPENCODE_HOST", "TURNS_INTERFACE", "Additions", "Composition",
           "Context", "NoBrief", "NotYet", "PromptFile", "SettingsFile", "TooLong",
           "TurnsAdditions", "Unreadable",
           "build", "compose", "context", "child_env", "first_turn", "host_script",
           "identity_block", "installed", "launch_additions", "moxi_command", "opencode_host_script",
           "pi_leg_available", "scrub", "stamps",
           "write_prompt"]
