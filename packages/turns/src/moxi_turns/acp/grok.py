"""Grok Build's ACP profile (`grok agent --no-leader stdio`).

Grok sends no `agentInfo`, so the host knows it by the `x.ai/` extensions its capabilities
name (`is_grok`). Its private extension layer carries questions, steering, live work and
client hooks. The hooks judge calls that Grok would run without a permission request. Text
a guard adds to a call it allows goes out after the call: Grok drops what a hook before
one adds, and passes on what a hook after one does (`hook_run`). Grok
takes its permission posture from several config layers and shows it nowhere over ACP, so
`off_posture` reads those layers before each session the host opens.

The host names itself to Grok (`clientIdentifier`), so an always-allow given in Moxi is
saved apart from the person's own. A new session takes Moxi's start context and
instructions as its `rules`. The launcher's `bypassPermissions` and `auto` set Grok's
always-approve and auto modes as each session opens; the host reads no mode back, since
Grok shows none it can be trusted for. An MCP server's question, the plan approval and the
folder-trust prompt are questions on the Sessions page, and a clear with `stop_shells`
stops the left session's background tasks.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import plistlib
import subprocess
import sys
import tomllib
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from weakref import WeakKeyDictionary
from moxi_turns.grok_user import HOST_ENV
from moxi_turns.results import Agent

from .profiles import Profile
from .wire import AcpError

#: The `defaultMode` values that change what Grok asks about: each lets some calls run,
#: or refuses them, with no question to the person.
OFF_MODES = ("acceptEdits", "auto", "bypassPermissions", "dontAsk", "plan")
#: The `[ui] permission_mode` values of Grok's own `config.toml` that let calls run unasked:
#: `auto` lets a file edit through and judges a shell command by itself. Grok matches them
#: by letter case, and asks under any other value.
OWN_OFF_MODES = ("always-approve", "auto", "bypassPermissions")
#: Claude Code's managed settings file, by `sys.platform`, where Grok reads it.
MANAGED = {
    "darwin": "/Library/Application Support/ClaudeCode/managed-settings.json",
    "linux": "/etc/claude-code/managed-settings.json",
}
SETTINGS = ("settings.json", "settings.local.json")
SYSTEM_GROK = Path("/etc/grok")
MDM_DOMAIN = "ai.x.grok"
MDM_REQUIREMENTS = "requirements_toml_base64"
HOOKS = {
    "PreToolUse": [{"hookCallbackIds": ["moxi-pre"]}],
    "PostToolUse": [{"hookCallbackIds": ["moxi-post"]}],
}
#: The launcher's `permission_mode` values Grok takes over ACP, each with the field of a
#: session's `_meta` that sets it as the session opens: always-approve and auto. The
#: default sends neither.
MODES = {"bypassPermissions": "yoloMode", "auto": "autoMode", "default": ""}
#: Why turns can't show the guards see every call of a Grok whose asking is off.
PROMPTS_OFF_GAP = ("on Grok Build a file named with @ in a message is attached without a "
                   "tool call, so no guard judges it")
#: The choices of the plan's question, and the outcome each answers Grok with.
PLAN_CHOICES = {"Approve the plan": "approved", "Keep planning": "cancelled",
                "Drop the plan": "abandoned"}
#: The choices of the folder-trust question; only the first trusts the folder.
TRUST_CHOICES = ("Trust this folder", "Don't trust it")

def _home_dir(env: Mapping[str, str]) -> Path:
    named = env.get("USERPROFILE" if os.name == "nt" else "HOME")
    return Path(named) if named else Path.home()


def _project_dirs(cwd: Path) -> list[Path]:
    """`cwd` and each folder above it up to the git repository's root; `cwd` alone
    outside a repository."""
    for depth, parent_dir in enumerate((cwd, *cwd.parents)):
        if (parent_dir / ".git").exists():
            return [cwd, *cwd.parents][:depth + 1]
    return [cwd]


def settings_files(cwd: str, env: Mapping[str, str]) -> Iterator[Path]:
    """Every Claude Code settings file Grok may take a permission mode from in a session
    started in `cwd`, the person's own first. Grok does not follow `CLAUDE_CONFIG_DIR`."""
    managed = MANAGED.get(sys.platform)
    if managed is not None:
        yield Path(managed)
    seen = set()
    for base_dir in (_home_dir(env), *_project_dirs(Path(os.path.abspath(cwd)))):
        if base_dir in seen:
            continue
        seen.add(base_dir)
        for name in SETTINGS:
            yield base_dir / ".claude" / name


def own_config(env: Mapping[str, str]) -> Path:
    """The person's own Grok `config.toml`: under `GROK_HOME`, else in the home folder."""
    named = env.get("GROK_HOME")
    return (Path(named) if named else _home_dir(env) / ".grok") / "config.toml"


def managed_files(env: Mapping[str, str]) -> tuple[Path, ...]:
    """The fleet-default files Grok 1.0.116 reads, in precedence order."""
    home = own_config(env).parent
    return (() if sys.platform == "win32" else (SYSTEM_GROK / "managed_config.toml",)) \
        + (home / "managed_config.toml",)


def requirements_files(env: Mapping[str, str]) -> tuple[Path, ...]:
    """The requirements files Grok 1.0.116 reads, lowest precedence first."""
    home = own_config(env).parent
    return (home / "requirements.toml",) + (() if sys.platform == "win32" else (
        SYSTEM_GROK / "requirements.toml",))


def _mdm_config() -> dict | None:
    """The macOS MDM requirements payload, absent off macOS and when no domain exists."""
    if sys.platform != "darwin":
        return {}
    try:
        result = subprocess.run(("/usr/bin/defaults", "export", MDM_DOMAIN, "-"),
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=2, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return {}
    try:
        value = plistlib.loads(result.stdout)
    except (plistlib.InvalidFileException, ValueError):
        return None
    if not isinstance(value, dict):
        return None
    payload = value.get(MDM_REQUIREMENTS)
    if payload is None:
        return {}
    if not isinstance(payload, str):
        return None
    try:
        text = base64.b64decode(payload, validate=True).decode("utf-8")
        decoded = tomllib.loads(text)
    except (binascii.Error, UnicodeError, ValueError):
        return None
    return decoded if isinstance(decoded, dict) else None


def _settings(path: Path) -> dict:
    """One Claude Code settings file's table; empty where there is none or it does not
    read, as Grok takes such a file."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _config(path: Path) -> dict | None:
    """One `config.toml`'s table: empty where there is no file, None where it does not read
    here. Grok's own reader takes forms this one refuses, so None says nothing about it."""
    try:
        return tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (FileNotFoundError, NotADirectoryError):
        return {}
    except (OSError, ValueError):
        return None


def _table(data: Mapping, name: str) -> Mapping:
    found = data.get(name)
    return found if isinstance(found, dict) else {}


def _default_mode(path: Path) -> str | None:
    """The `defaultMode` Grok reads from one settings file: under `permissions`, else at
    the top level. None where there is none."""
    data = _settings(path)
    permissions = _table(data, "permissions")
    mode = permissions.get("defaultMode", data.get("defaultMode"))
    return mode if isinstance(mode, str) else None


def _merge(base: dict, more: Mapping) -> dict:
    """The shallow table merge Grok's posture keys need."""
    merged = dict(base)
    for key, value in more.items():
        if isinstance(value, Mapping) and isinstance(merged.get(key), Mapping):
            merged[key] = {**merged[key], **value}
        else:
            merged[key] = value
    return merged


def _source(layers: Iterable[tuple[object, Mapping]], table: str, key: str) -> object:
    """The highest-precedence layer that supplies ``table.key``."""
    for source, data in reversed(tuple(layers)):
        if key in _table(data, table):
            return source
    raise KeyError(f"no source for {table}.{key}")


def _sandbox_active(data: Mapping, env: Mapping[str, str]) -> bool:
    """Whether Grok is asked to apply a sandbox profile for this process."""
    selected = env.get("GROK_SANDBOX")
    if selected is None:
        selected = _table(data, "sandbox").get("profile")
    if not isinstance(selected, str):
        return False
    return selected.strip().casefold() not in ("", "0", "disabled", "false", "off")


def _always_locked(required: Mapping) -> bool:
    """Whether the requirements layers lock always-approve off. Grok takes neither lock from
    the person's own or the managed config."""
    ui = _table(required, "ui")
    return ui.get("disable_bypass_permissions_mode") is True or ui.get("yolo") is False


def _posture_reason(data: Mapping, layers: Iterable[tuple[object, Mapping]], *,
                    always_locked: bool, sandbox_active: bool) -> str | None:
    layers = tuple(layers)
    ui = _table(data, "ui")
    mode = ui.get("permission_mode")
    if mode in OWN_OFF_MODES:
        if mode == "auto" or not always_locked:
            source = _source(layers, "ui", "permission_mode")
            return f"{source} sets permission_mode {mode!r} under [ui]"
    elif "permission_mode" not in ui:
        approval = ui.get("approval_mode")
        if approval == "always-approve" and not always_locked:
            return (f"{_source(layers, 'ui', 'approval_mode')} sets approval_mode "
                    "'always-approve' under [ui]")
        if ui.get("yolo") is True and not always_locked:
            return f"{_source(layers, 'ui', 'yolo')} sets yolo true under [ui]"
    if sandbox_active and _table(data, "sandbox").get("auto_allow_bash") is True:
        return (f"{_source(layers, 'sandbox', 'auto_allow_bash')} sets auto_allow_bash "
                "true under [sandbox]")
    return None


def off_posture(cwd: str, env: Mapping[str, str]) -> str | None:
    """Why a session in `cwd` is off the default posture: the first file that gives Grok
    another permission mode, and the mode, or the person's own `config.toml` where it
    can't be read. None when every file leaves Grok asking."""
    for path in settings_files(cwd, env):
        mode = _default_mode(path)
        if mode in OFF_MODES:
            return (f"{path} sets defaultMode {mode!r}, which Grok takes as its own "
                    "permission mode")
    resolved: dict = {}
    required: dict = {}
    layers: list[tuple[object, Mapping]] = []
    requirements = requirements_files(env)
    for path in (*managed_files(env), own_config(env), *requirements):
        data = _config(path)
        if data is None:
            return f"{path} could not be read, so the permission posture it sets is not known"
        if data:
            resolved = _merge(resolved, data)
            layers.append((path, data))
            if path in requirements:
                required = _merge(required, data)
    mdm = _mdm_config()
    if mdm is None:
        return f"macOS MDM {MDM_DOMAIN} could not be read"
    if mdm:
        resolved = _merge(resolved, mdm)
        required = _merge(required, mdm)
        layers.append((f"macOS MDM {MDM_DOMAIN}", mdm))
    sandbox_active = _sandbox_active(resolved, env)
    if sandbox_active and env.get("GROK_SANDBOX_AUTO_ALLOW_BASH", "").strip().casefold() \
            in ("1", "true", "yes", "on"):
        return ("GROK_SANDBOX_AUTO_ALLOW_BASH turns bash permission prompts off while a "
                "sandbox profile is active")
    return _posture_reason(resolved, layers, always_locked=_always_locked(required),
                           sandbox_active=sandbox_active)


def is_grok(initialized: Mapping[str, object]) -> bool:
    """Whether an `initialize` answer is Grok Build's: its capabilities name `x.ai/`
    extensions. It offers other sign-in methods in each sign-in setup, so none is a mark."""
    meta = _table(_table(initialized, "agentCapabilities"), "_meta")
    return any(str(name).startswith("x.ai/") for name in meta)


def tool_name(call: Mapping[str, object]) -> str | None:
    meta = _table(_table(call, "_meta"), "x.ai/tool")
    named = meta.get("name") or call.get("name") or call.get("title")
    return named if isinstance(named, str) and named else None


def session_meta(_launch: Mapping[str, object]) -> Mapping[str, object]:
    return {"askUserQuestion": True, "x.ai/hooks": HOOKS}


def _answer_question(action: str, content: Mapping[str, object]) -> dict:
    if action == "accept":
        return {"outcome": "accepted", "answers": dict(content)}
    return {"outcome": "cancelled"}


def _requesting_session(params: Mapping[str, object]) -> object:
    meta = _table(params, "_meta")
    child = meta.get("x.ai/requestingSessionId")
    return child if isinstance(child, str) and child else params.get("sessionId")


def ask_user_question(host, params: Mapping[str, object]):
    questions = params.get("questions")
    questions = questions if isinstance(questions, list) else []
    properties = {}
    required = []
    for index, item in enumerate(questions):
        if not isinstance(item, Mapping):
            continue
        text = item.get("question")
        key = text if isinstance(text, str) and text else f"question-{index + 1}"
        options = item.get("options")
        labels = [one.get("label") for one in options if isinstance(one, Mapping)
                  and isinstance(one.get("label"), str)] if isinstance(options, list) else []
        field: dict[str, object] = {"type": "array" if item.get("multiSelect") else "string"}
        if labels:
            if field["type"] == "array":
                field["items"] = {"type": "string", "enum": labels}
            else:
                field["enum"] = labels
        properties[key] = field
        required.append(key)
    title = next(iter(properties), "Question")
    return host.profile_question(
        title=title, detail={"questions": questions, "toolCallId": params.get("toolCallId")},
        schema={"type": "object", "properties": properties, "required": required},
        session_id=_requesting_session(params), answer=_answer_question)


def _answer_elicit(action: str, content: Mapping[str, object]) -> dict:
    """An MCP server's question is answered with `outcome` in place of `action`."""
    if action == "accept":
        return {"outcome": "accept", "content": dict(content)}
    return {"outcome": action}


def mcp_elicit(host, params: Mapping[str, object]):
    """An MCP server's question (`_x.ai/mcp/elicit`), asked as a question of the session or
    subagent it comes from, and judged as Grok's own question is. A mode but `form` is
    refused as the standard elicitation refuses it."""
    if params.get("mode", "form") != "form":
        raise AcpError(-32601, "only form elicitation is offered")
    schema = params.get("requestedSchema")
    server = params.get("serverName")
    server = server if isinstance(server, str) and server else "an MCP server"
    return host.profile_question(
        title=str(params.get("message") or "question"),
        detail={"toolCallId": params.get("toolCallId"), "serverName": server,
                "title": f"Asked by the MCP server {server}"},
        schema=schema if isinstance(schema, dict) else {},
        session_id=_requesting_session(params), answer=_answer_elicit)


def _answer_plan(action: str, content: Mapping[str, object]) -> dict:
    """The plan's answer: an accepted choice gives its outcome, with the text as feedback
    where planning goes on; anything else keeps planning."""
    choice = content.get("choice") if action == "accept" else None
    outcome = PLAN_CHOICES.get(choice) if isinstance(choice, str) else None
    if outcome is None:
        return {"outcome": "cancelled"}
    feedback = content.get("feedback")
    if outcome == "cancelled" and isinstance(feedback, str) and feedback.strip():
        return {"outcome": outcome, "feedback": feedback}
    return {"outcome": outcome}


def exit_plan_mode(host, params: Mapping[str, object]):
    """Grok asks to leave plan mode with its plan (`_x.ai/exit_plan_mode`): one question
    with the plan's text, a choice of approving, planning on or dropping it, and what to
    change."""
    plan = params.get("planContent")
    plan = plan if isinstance(plan, str) else None
    schema = {"type": "object", "properties": {
        "choice": {"type": "string", "enum": list(PLAN_CHOICES),
                   "description": "Approve leaves plan mode, keep planning asks Grok to "
                                  "revise it, drop leaves plan mode without it"},
        "feedback": {"type": "string",
                     "description": "What to change, when planning goes on"}}}
    return host.profile_question(
        title="Grok asks to leave plan mode with this plan" if plan is not None
        else "Grok asks to leave plan mode, and gave no plan",
        detail={"toolCallId": params.get("toolCallId"), "title": "Grok's plan",
                "rawInput": {"plan": plan if plan is not None else "Grok gave no plan"}},
        schema=schema, session_id=_requesting_session(params), answer=_answer_plan)


def _answer_trust(action: str, content: Mapping[str, object]) -> dict:
    """Only an accepted trusting choice trusts the folder."""
    trusted = action == "accept" and content.get("choice") == TRUST_CHOICES[0]
    return {"outcome": "trust" if trusted else "reject"}


def trust_request(host, params: Mapping[str, object]):
    """Grok asks whether to trust a folder with project configuration
    (`_x.ai/folder_trust/request`): a question of the main session, which no guard judges
    and nothing answers beforehand. Grok stores the trust itself."""
    asked_dir = params.get("workspace") or params.get("cwd")
    asked_dir = asked_dir if isinstance(asked_dir, str) and asked_dir else host.cwd
    kinds = params.get("configKinds")
    kinds = [kind for kind in kinds if isinstance(kind, str)] if isinstance(kinds, list) \
        else []
    found = f" Grok found its {', '.join(kinds)} configuration." if kinds else ""
    title = (f"Trust the folder {asked_dir}? Trusting it lets that project's MCP servers and "
             f"hooks run.{found}")
    return host.profile_question(
        title=title,
        detail={"title": "Folder trust", "rawInput": {
            "cwd": params.get("cwd"), "workspace": params.get("workspace"),
            "configKinds": kinds}},
        schema={"type": "object", "properties": {"choice": {
            "type": "string", "enum": list(TRUST_CHOICES),
            "description": "Grok asks once per folder it doesn't trust yet"}}},
        session_id=None, answer=_answer_trust, judged=False)


def stop_task(session_id: str, task_id: str) -> tuple[str, Mapping[str, object]]:
    return "_x.ai/task/kill", {"sessionId": session_id, "taskId": task_id}


def task_stopped(answer: object) -> str | None:
    """None where Grok's answer to a kill says the task is stopped or gone (`killed`,
    `not_found`, or a session it no longer has, whose close ended its shells), else why
    it is left."""
    inner = answer.get("result") if isinstance(answer, Mapping) else None
    outcome = inner.get("outcome") if isinstance(inner, Mapping) else None
    if outcome in ("killed", "not_found"):
        return None
    error = answer.get("error") if isinstance(answer, Mapping) else None
    if error == "session not found":
        return None
    if isinstance(error, str) and error:
        return error
    return f"Grok answered the stop with {outcome!r}" if outcome else \
        "Grok's answer to the stop holds no outcome"


#: By host, then by the session that called: the texts guards added before a call, held
#: until a call of that session has run. Changed under the host's lock.
_HELD: WeakKeyDictionary = WeakKeyDictionary()


def _hold(host, sid: object, text: str) -> None:
    """Keep `text` for the next call of `sid` that has run, each text once."""
    with host._lock:  # noqa: SLF001 -- the profile's state goes under the host's lock
        texts = _HELD.setdefault(host, {}).setdefault(sid, [])
        if text not in texts:
            texts.append(text)


def _take_held(host, sid: object) -> list[str]:
    with host._lock:  # noqa: SLF001 -- as in _hold
        return _HELD.get(host, {}).pop(sid, [])


def hook_run(host, params: Mapping[str, object]) -> dict:
    """Answer one client hook of Grok's. Text a guard adds before a call is held and given
    with the answer after the session's next call that ran, since Grok shows its model
    nothing a hook before a call adds, in any shape (seen on 1.0.116)."""
    sid = _requesting_session(params)
    with host._lock:  # noqa: SLF001 -- the profile reads the host's owned session ids
        own = sid in host._own_session_ids  # noqa: SLF001
    frame = {
        "agent_id": None if own else sid,
        "cwd": params.get("cwd"),
        "is_error": params.get("isError"),
        "tool_input": params.get("toolInput"),
        "tool_name": params.get("toolName"),
        "tool_response": params.get("toolResult"),
        "tool_use_id": params.get("toolUseId"),
    }
    event = str(params.get("hookEventName") or "")
    answer = host.client_hook(event, frame)
    if answer.get("deny") is not None:
        return {"decision": "deny", "reason": answer["deny"]}
    context = answer.get("context")
    if event == "pre_tool_use":
        if context:
            _hold(host, sid, context)
        return {}
    texts = _take_held(host, sid) if event == "post_tool_use" else []
    if context:
        texts.append(context)
    return {"additionalContext": "\n".join(texts)} if texts else {}


def _state(value: object) -> tuple[str, bool]:
    state = str(value or "running").casefold().replace("cancelled", "stopped")
    state = {"complete": "done", "completed": "done", "canceled": "stopped"}.get(state,
                                                                                      state)
    if state not in ("pending", "running", "waiting", "idle", "done", "failed", "stopped"):
        state = "running"
    return state, state in ("done", "failed", "stopped")


def _agent(item: Mapping[str, object], kind: str) -> Agent | None:
    keys = ("sessionId", "session_id", "subagentId", "subagent_id", "taskId", "task_id", "id")
    ident = next((item.get(key) for key in keys if isinstance(item.get(key), str)), None)
    if not ident:
        return None
    state, final = _state(item.get("status") or item.get("state"))
    title = item.get("description") or item.get("title") or item.get("command")
    parent = item.get("parentSessionId") or item.get("parent_session_id")
    return Agent(str(ident), kind, state, final,
                 description=title if isinstance(title, str) else None,
                 parent_id=parent if isinstance(parent, str) else None)


def _listed(answer: object, key: str) -> list[Mapping[str, object]]:
    """The list in one of Grok's answers, which hold it inside a `result` of their own. An
    answer without it raises, so that the host doesn't read it as an empty list."""
    inner = answer.get("result") if isinstance(answer, Mapping) else None
    values = inner.get(key) if isinstance(inner, Mapping) else None
    if not isinstance(values, list):
        raise ValueError(f"Grok's answer holds no {key}")
    return [item for item in values if isinstance(item, Mapping)]


def listed_subagents(answer: object) -> tuple[Agent, ...]:
    return tuple(entry for item in _listed(answer, "subagents")
                 if (entry := _agent(item, "subagent")) is not None)


def listed_tasks(answer: object) -> tuple[Agent, ...]:
    """Grok's background commands. Its list also holds the commands a call still waits for,
    and gives an end as `completed` with an exit code in place of a status."""
    found = []
    for item in _listed(answer, "tasks"):
        if item.get("is_backgrounded") is False:
            continue
        status = "running"
        if item.get("completed") is True:
            status = ("stopped" if item.get("explicitly_killed") is True
                      else "completed" if item.get("exit_code") == 0 else "failed")
        entry = _agent({**item, "status": status}, "shell")
        if entry is not None:
            found.append(entry)
    return tuple(found)


def session_notification(host, params: Mapping[str, object]) -> dict:
    host._idle_notice(dict(params))  # noqa: SLF001 -- same method's profile extension
    update = params.get("update")
    if not isinstance(update, Mapping):
        return {}
    kind = str(update.get("sessionUpdate") or "").casefold()
    if ("subagent" in kind or kind == "background_tasks") \
            and host.left_session(params.get("sessionId")):
        return {}
    if kind == "interaction_resolved":
        host.withdraw_profile_question(update.get("tool_call_id") or update.get("toolCallId"))
    elif "subagent" in kind:
        entry = _agent(update, "subagent")
        if entry is not None:
            host.record_agent(entry)
    elif kind == "background_tasks":
        # Each notice lists every background command of the session, the ended ones too.
        tasks = update.get("tasks")
        for item in tasks if isinstance(tasks, list) else ():
            entry = _agent(item, "shell") if isinstance(item, Mapping) else None
            if entry is not None:
                host.record_agent(entry)
    if kind == "response_completed" and isinstance(update.get("usage"), Mapping):
        host._update({"sessionUpdate": "usage_update", **update["usage"]},  # noqa: SLF001
                     session_id=params.get("sessionId"))
    return {}


def steer(session_id: str, text: str) -> tuple[str, Mapping[str, object]]:
    return "_x.ai/interject", {"sessionId": session_id, "text": text}


PROFILE = Profile(
    name="grok",
    title="Grok Build",
    command=lambda _settings, _env: ("grok", "agent", "--no-leader", "stdio"),
    tested="1.0.116",
    version_cmd=("grok", "--version"),
    is_agent=is_grok,
    sign_in_with="run `grok` and sign in there",
    key_env=("XAI_API_KEY", "GROK_CODE_XAI_API_KEY"),
    # The mark: on Moxi's own screen turns' Grok hook lets a call run unless a guard's own
    # judge refuses it.
    spawn_env={"GROK_DISABLE_AUTOUPDATER": "1", HOST_ENV: "1"},
    session_meta=session_meta,
    initialize_meta={"clientIdentifier": "moxi"},
    rules_meta_key="rules",
    modes_at_open=True,
    mentions="grok",
    stop_shell=(stop_task, task_stopped),
    prompts_off_gap=PROMPTS_OFF_GAP,
    client_meta={"x.ai/folderTrust": {"interactive": True}},
    instructions="first-prompt",
    start_context="first-prompt",
    self_start=True,
    idle_method="_x.ai/session_notification",
    idle_signal="turn_completed",
    # Its last update comes before a prompt's response, and work it begins by itself can
    # start within a tenth of a second of one.
    late_grace_ms=0,
    hooks={"after": True, "pre": True, "registered": True},
    tool_name=tool_name,
    pre_tool_complete=True,
    guard_note=("Grok client hooks judge every tool call before it runs, including a "
                "subagent's and an MCP call; Grok runs a call that the host leaves "
                "unanswered for 30 s"),
    question_tool="ask_user_question",
    extensions={
        "_x.ai/ask_user_question": ask_user_question,
        "_x.ai/exit_plan_mode": exit_plan_mode,
        "_x.ai/folder_trust/request": trust_request,
        "_x.ai/hooks/run": hook_run,
        "_x.ai/mcp/elicit": mcp_elicit,
        "_x.ai/session_notification": session_notification,
    },
    steer=steer,
    agent_lists={
        "_x.ai/subagent/list_running": listed_subagents,
        "_x.ai/task/list": listed_tasks,
    },
    no_ask_modes=("bypassPermissions", "auto"),
    modes=MODES,
    off_posture=off_posture,
    doctor_notes={
        "sandbox": "Grok applies the sandbox your own Grok config or GROK_SANDBOX names; "
                   "it has no OS sandbox on Windows",
        "terms": "xAI's terms of service could not be read when this profile was written; "
                 "its docs offer ACP for running Grok Build in other apps",
    },
)


__all__ = ["OFF_MODES", "OWN_OFF_MODES", "PROFILE",
           "is_grok", "managed_files", "off_posture", "own_config",
           "requirements_files", "settings_files"]
