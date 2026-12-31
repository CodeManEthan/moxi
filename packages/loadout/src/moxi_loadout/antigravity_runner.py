"""The hook runner's way for Antigravity: agy's call in Claude's terms to the hook, and the
hook's answer in a form agy was shown to take. The runner builds every answer itself, since
one unknown key makes agy drop the whole answer, and agy reads an answer at exit 0 alone."""

from __future__ import annotations

import json
import os
import sys

from moxi_loadout import antigravity_calls as calls
from moxi_loadout import hook_runner
from moxi_loadout.hook_runner import Refuse

_REFUSED = "A hook refused the call"
_CONTINUED = "A hook asked for one more turn"
_NO_STOP = ("A hook asked to stop, and nothing after a call stops Antigravity, so the session "
            "goes on")
_LIMITS = ("ask", "block", "defer", "deny")


class _Input:
    """One call, or one part of an edit with several, as a guard gets it."""

    def __init__(self, name: str, fields: dict, *, call=None, own: str = "",
                 part: int | None = None):
        self.name = name
        self.fields = fields
        self.call = call
        self.own = own
        self.part = part

    def overwrite(self, changed: dict) -> dict:
        """agy's own `overwrite` for the fields `changed` sets otherwise than the guard was
        given them; refuses what agy can't take."""
        moved = {key: value for key, value in changed.items()
                 if self.fields.get(key, _ABSENT) != value}
        if not moved:
            return {}
        call = self.call
        own_names = {claude: own for own, claude in call.fields.items()} if call else {}
        out = {own_names.get(key, key): value for key, value in moved.items()}
        if call is None or self.part is not None or out.keys() - set(call.changes):
            raise Refuse(f"The hook changed the input of {self.own or self.name}, which "
                         "Antigravity takes for a command alone, so loadout refuses the call")
        if not all(isinstance(value, str) for value in out.values()):
            raise Refuse("The hook returned a command that is not text")
        try:
            json.dumps(out, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError as exc:
            raise Refuse("The hook returned an updatedInput with an incomplete Unicode "
                         "character") from exc
        return out


_ABSENT = object()


def _inputs(tool_call: dict, finders: list, cwd: str):
    """The calls a guard is asked about: none when the matcher means none, one for each
    part of an edit with several, else one."""
    own, args = tool_call.get("name"), tool_call.get("args")
    if not isinstance(own, str) or not isinstance(args, dict):
        raise ValueError("expected a tool name and an args object")
    if own == calls.MCP_TOOL and (name := calls.mcp_name(args)) is not None:
        if any(finds(name) for finds in finders):
            yield _Input(name, args.get(calls.MCP_FIELDS[2], {}), own=own)
        return
    call = calls.CALLS.get(own)
    if call is None or not call.names:
        if any(finds(own) for finds in finders):
            yield _Input(own, args, own=own)
        return
    for finds in finders:
        if names := call.matching(own, finds, windows=hook_runner._WINDOWS):
            break
    else:
        return
    fields = hook_runner._rename(args, call.fields)
    if isinstance(path := fields.get("file_path"), str) and path:
        fields["file_path"] = hook_runner._absolute(path, cwd)
    parts = args.get(call.parts) if call.parts else None
    if isinstance(parts, list):
        if not parts or not all(isinstance(part, dict) for part in parts):
            raise Refuse(f"A hook could not read the parts of Antigravity's {own} call")
        fields.pop(call.parts, None)
        for position, part in enumerate(parts):
            yield _Input(names[0], dict(fields, **hook_runner._rename(part, call.fields)),
                         call=call, own=own, part=position)
        return
    yield _Input(names[0], fields, call=call, own=own)


def claude_input(event: str, payload: dict, cwd: str) -> dict:
    """agy's common fields under Claude's names. agy's own input is never handed on."""
    out = {"hook_event_name": event, "cwd": cwd}
    for own, claude in (("conversationId", "session_id"), ("transcriptPath", "transcript_path")):
        if isinstance(value := payload.get(own), str):
            out[claude] = value
    if event == "Stop":
        out["stop_hook_active"] = payload.get("continuationActive") is True
    return out


def _reason(text, fallback: str) -> str:
    return text if isinstance(text, str) and text.strip() else fallback


def _limit(event: str, code: int, stdout: bytes, stderr: bytes) -> tuple[dict, str | None]:
    """The hook's answer in Claude's terms, and the reason of a limit it gives, if any."""
    answer = hook_runner._answer(event, code, stdout, stderr, None)
    specific = answer.get("hookSpecificOutput")
    specific = specific if isinstance(specific, dict) else {}
    if answer.get("continue") is False:
        return answer, _reason(answer.get("stopReason"), _REFUSED)
    if answer.get("decision") in _LIMITS:
        return answer, _reason(answer.get("reason"), _REFUSED)
    decision = specific.get("permissionDecision")
    if event == "PreToolUse" and decision in _LIMITS:
        said = _reason(specific.get("permissionDecisionReason"), "")
        if decision == "ask":
            return answer, (f"{(said or 'The hook asks for approval').rstrip('.')}. Antigravity "
                            "can't be shown to ask, so loadout refuses the call.")
        if decision == "defer":
            return answer, "The hook deferred its decision, and Antigravity would let the call proceed"
        return answer, said or _REFUSED
    return answer, None


def _plain(stdout: bytes) -> str:
    try:
        json.loads(stdout)
    except (ValueError, UnicodeError):
        return stdout.decode("utf-8", errors="replace").strip()
    return ""


def _answer(event: str, payload: dict, cwd: str, run_dir: str, env: dict, argv: list[str],
            matchers: list[str], timeout_s: float) -> dict:
    """The guards' combined answer, in agy's words."""
    import time
    from subprocess import SubprocessError, TimeoutExpired

    from moxi_loadout import hook_calls

    base = claude_input(event, payload, cwd)
    finders = [hook_runner._matcher(matcher) for matcher in
               ([""] if event in hook_calls.NO_MATCHER else matchers)]
    tool_call = payload.get("toolCall")
    if event in hook_calls.TOOL_EVENTS:
        if not isinstance(tool_call, dict):
            raise ValueError("expected a toolCall object")
        inputs = list(_inputs(tool_call, finders, cwd))
        if isinstance(tool_call.get("id"), str):
            base["tool_use_id"] = tool_call["id"]
        if event == "PostToolUse":
            for own, claude in (("result", "tool_response"), ("error", "error")):
                if isinstance(value := payload.get(own), str) and (value or own == "result"):
                    base[claude] = value
    else:
        inputs = [None]
    if not inputs:
        return {}

    deadline = time.monotonic() + timeout_s
    overwrite, texts, replaced, crash = {}, [], None, None
    for tool in inputs:
        call = base if tool is None else dict(base, tool_name=tool.name, tool_input=tool.fields)
        remaining_s = deadline - time.monotonic()
        try:
            if remaining_s <= 0:
                raise TimeoutExpired(argv, timeout_s)
            code, stdout, stderr = hook_runner._run_command(
                argv, json.dumps(call).encode("utf-8"), run_dir, env, remaining_s)
        except (OSError, SubprocessError):
            if crash:
                break
            if overwrite or texts or replaced is not None:
                if event == "PreToolUse":
                    raise Refuse(hook_runner._LIMIT_THEN_FAILURE) from None
                break
            raise
        if code not in (0, 2):
            crash = crash or hook_runner._guard_crash(event, code, stderr)
            continue
        answer, limit = _limit(event, code, stdout, stderr)
        specific = answer.get("hookSpecificOutput")
        specific = specific if isinstance(specific, dict) else {}
        if event == "PreToolUse":
            if limit is not None:
                return {"decision": "deny", "reason": limit}
            if isinstance(changed := specific.get("updatedInput"), dict) and tool is not None:
                overwrite.update(tool.overwrite(changed))
            elif "updatedInput" in specific:
                raise Refuse("The hook returned an updatedInput that is not an object")
            continue
        if event in ("PostToolUse", "Stop") and answer.get("decision") == "block":
            reason = answer.get("reason")
            if event == "Stop" or (isinstance(reason, str) and reason):
                texts.append(reason if isinstance(reason, str) else "")
        if event == "PostToolUse" and answer.get("continue") is False:
            texts.append(_reason(answer.get("stopReason"), _NO_STOP))
        if (event != "Stop" and isinstance(context := specific.get("additionalContext"), str)
                and context):
            texts.append(context)
        if event == "SessionStart" and code == 0 and (plain := _plain(stdout)):
            texts.append(plain)
        for key in ("updatedToolOutput", "updatedMCPToolOutput"):
            if event == "PostToolUse" and key in specific:
                value = specific[key]
                replaced = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if crash and not (overwrite or texts or replaced is not None):
        raise ValueError(crash)
    if crash and event == "PreToolUse":
        raise Refuse(hook_runner._LIMIT_THEN_FAILURE)
    return _out(event, base, overwrite, texts, replaced)


def _out(event: str, base: dict, overwrite: dict, texts: list[str], replaced) -> dict:
    """agy's answer, built from `ANSWER_FIELDS` alone."""
    text = "\n".join(dict.fromkeys(texts))
    out: dict = {}
    if event == "PreToolUse" and overwrite:
        out = {"decision": "allow", "overwrite": overwrite}
    elif event == "SessionStart" and text:
        out = {"injectSteps": [{"systemMessage": {"systemMessage": text}}]}
    elif event == "Stop" and texts:
        out = {"decision": "continue", "reason": _reason(texts[0], _CONTINUED)}
    elif event == "PostToolUse" and replaced is not None:
        out = {"overwriteResult": replaced + (f"\n\n{text}" if text else "")}
    elif event == "PostToolUse" and text:
        result = base.get("tool_response")
        if base.get("error") or not isinstance(result, str):
            sys.stderr.write("moxi-loadout-hook: Antigravity takes no text after a call that "
                             "failed or gave no result, so the hook's text was dropped\n")
            return {}
        out = {"overwriteResult": f"{result}\n\n{text}" if result else text}
    return {key: value for key, value in out.items() if key in calls.ANSWER_FIELDS[event]}


def run(table: str, hook: str, body: bytes) -> int:
    """Answer one of agy's hook calls for the table's line `hook`."""
    payload = json.loads(body.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("expected a JSON object on stdin")
    with open(hook_runner._table_path(table), encoding="utf-8") as fh:
        line = json.load(fh)["antigravity"][hook]
    _, command, _, timeout_s = hook_runner.hook_values(line, calls.EVENTS)
    event = payload.get("hookEventName")
    current, *previous = hook_runner.hook_selectors(line, calls.EVENTS)
    matchers = [matcher for selected, matcher in (*previous, current) if selected == event]
    if not matchers:
        return 0
    cwd = payload.get("cwd")
    run_dir = os.getcwd()
    if isinstance(cwd, str) and os.path.isabs(cwd):
        if os.path.isdir(cwd):
            run_dir = cwd
    else:
        cwd = run_dir
    env = dict(os.environ)
    roots = payload.get("workspacePaths")
    root = roots[0] if isinstance(roots, list) and roots and isinstance(roots[0], str) else cwd
    env[hook_runner._PROJECT_DIR_ENV] = root
    argv = hook_runner._shell(command, env)
    try:
        answer = _answer(event, payload, cwd, run_dir, env, argv, matchers, timeout_s)
    except Refuse as exc:
        if event != "PreToolUse":
            raise ValueError(str(exc)) from None
        answer = {"decision": "deny", "reason": str(exc)}
    hook_runner._write_answer(answer)
    return 0


__all__ = ["claude_input", "run"]
