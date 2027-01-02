"""Run a manifest hook on Grok's or Muse's input, using the Claude Code hook contract.

The runner loads the table of calls of the harness it was called for alone."""

from __future__ import annotations

import json
import os
import sys

from moxi_loadout import hook_calls

_GIT_BASH_ENV = "CLAUDE_CODE_GIT_BASH_PATH"
_GIT_BASH_TMP_WARNING = "bash.exe: warning: could not find /tmp, please create!"
_GROK_HOOK_PREFIX = "GROK_HOOK_"
_PROJECT_DIR_ENV = "CLAUDE_PROJECT_DIR"
_WINDOWS = sys.platform == "win32"

_EXIT_BLOCKS = ("PostToolUse", "PreCompact", "Stop", "SubagentStop", "UserPromptSubmit")
_PATH_FIELDS = ("cwd", "file_path", "notebook_path")
_PATCH_HEADERS = {"Add": "Write", "Delete": "Edit", "Update": "Edit"}
_LIMIT_THEN_FAILURE = ("The hook gave an answer that limits the call and then failed "
                       "on another part of it")


class Refuse(ValueError):
    """A limitation must become a refusal because it cannot be carried over."""


def default_timeout_s(event: str) -> float:
    """Claude's default command budget in seconds for this event."""
    return {"SessionEnd": 1.5, "UserPromptSubmit": 30}.get(event, 600)


def _absolute(path: str, cwd: str) -> str:
    return os.path.abspath(os.path.join(cwd, os.path.expanduser(path)))


def _rename(fields: dict, names: dict) -> dict:
    return {names.get(key, key): value for key, value in fields.items()}


def _questions(fields: dict, names: dict, originals: list | None = None) -> dict:
    questions = fields.get("questions")
    if not names or not isinstance(questions, list):
        return fields
    items = []
    for position, question in enumerate(questions):
        if not isinstance(question, dict):
            items.append(question)
            continue
        renamed = _rename(question, names)
        if originals and position < len(originals) and isinstance(originals[position], dict):
            original = originals[position]
            if "id" in original:
                renamed.setdefault("id", original["id"])
        items.append(renamed)
    return dict(fields, questions=items)


def _agent_type(fields: dict, names: dict) -> dict:
    value = fields.get("subagent_type")
    if isinstance(value, str) and value in names:
        return dict(fields, subagent_type=names[value])
    return fields


def _row(name: str, fields: dict) -> hook_calls.Call:
    from moxi_loadout import grok_calls

    choices = grok_calls.CALLS.get(name)
    if not choices:
        return hook_calls.Call()
    return next((row for row in choices if row.fields.keys() & fields.keys()), choices[0])


def _mcp(name: str, fields: dict) -> tuple[str, dict, str] | None:
    if isinstance(fields.get("arguments"), dict):
        server, tool = fields.get("server"), fields.get("toolName")
        if isinstance(server, str) and isinstance(tool, str):
            return f"mcp__{server}__{tool}", fields["arguments"], "arguments"
    if isinstance(fields.get("tool_input"), dict):
        tool = fields.get("tool_name", name)
        if isinstance(tool, str) and "__" in tool:
            return _mcp_name(tool), fields["tool_input"], "tool_input"
    return None


def _mcp_name(own: str) -> str:
    return own if own.startswith("mcp__") else f"mcp__{own}"


class ToolInput:
    """A call handed to a guard, with the information needed to write its answer back."""

    def __init__(self, name: str, fields: dict, *, row: hook_calls.Call | None = None,
                 raw: dict | None = None, mcp_key: str = "", patch: bool = False):
        self.name = name
        self.fields = fields
        self.row = row
        self.raw = raw
        self.mcp_key = mcp_key
        self.patch = patch

    def rewrite(self, changed: dict) -> dict:
        from moxi_loadout import grok_calls

        if self.patch:
            if changed != self.fields:
                raise Refuse("A hook changed one file of an apply_patch call")
            return self.raw
        if self.mcp_key:
            return dict(self.raw, **{self.mcp_key: changed})
        if self.row is None:
            return changed
        fields = _rename(changed, {claude: own for own, claude in self.row.fields.items()})
        fields = _questions(fields, {claude: own for own, claude in self.row.question_fields.items()},
                            self.raw.get("questions"))
        if "Agent" in self.row.names:
            fields = _agent_type(fields, {claude: own for own, claude in
                                          grok_calls.EVENT_RENAMES["SubagentStart"].items()})
        if self.row is grok_calls.CALLS["hashline_edit"][0] and "new_string" in fields:
            edits = self.raw.get("edits")
            if not isinstance(edits, list) or len(edits) != 1 or not isinstance(edits[0], dict):
                raise Refuse("The changed input does not identify a single hashline edit")
            fields["edits"] = [dict(edits[0], content=fields.pop("new_string"))]
        for key in self.row.required:
            if key in self.raw:
                fields.setdefault(key, self.raw[key])
        for key in self.row.native_fields:
            if key in self.raw:
                fields.setdefault(key, self.raw[key])
        return fields


def _patch_files(text: str, cwd: str):
    """Yield the Claude input for each file named by an apply_patch operation."""
    lines = text.strip("\r\n").splitlines()
    if len(lines) < 3 or lines[0] != "*** Begin Patch" or lines[-1] != "*** End Patch":
        raise Refuse("A hook could not read the apply_patch call")
    position = 1
    while position < len(lines) - 1:
        header, separator, path = lines[position].partition(" File: ")
        action = header.removeprefix("*** ")
        if not header.startswith("*** ") or not separator or not path or action not in _PATCH_HEADERS:
            raise Refuse("A hook could not read a file header in the apply_patch call")
        position += 1
        destination = ""
        if action == "Update" and lines[position].startswith("*** Move to: "):
            destination = lines[position].removeprefix("*** Move to: ")
            if not destination:
                raise Refuse("A hook could not read the move in the apply_patch call")
            position += 1
        fields = {"file_path": _absolute(path, cwd)}
        if action == "Add":
            content = []
            while lines[position].startswith("+"):
                content.append(lines[position][1:] + "\n")
                position += 1
            fields["content"] = "".join(content)
        elif action == "Update":
            while lines[position].startswith(("@@", " ", "+", "-")) or (
                    lines[position] == "*** End of File"):
                position += 1
        yield _PATCH_HEADERS[action], fields
        if destination:
            yield "Edit", {"file_path": _absolute(destination, cwd)}


def _tool_inputs(payload: dict, finders: list, cwd: str):
    from moxi_loadout import grok_calls

    own, raw = payload.get("tool_name"), payload.get("tool_input")
    if not isinstance(own, str) or not isinstance(raw, dict):
        raise ValueError("expected a tool name and an input object")
    row = _row(own, raw)
    if own == "apply_patch":
        if not any(row.matching(own, finds) for finds in finders):
            return
        patch = raw.get("patch")
        if not isinstance(patch, str):
            raise Refuse("A hook could not read the apply_patch call")
        seen = set()
        for name, fields in _patch_files(patch, cwd):
            choices = (name, "MultiEdit", own) if name == "Edit" else (name, own)
            named = next((choice for finds in finders for choice in choices if finds(choice)), None)
            identity = (name, fields["file_path"])
            if named and identity not in seen:
                seen.add(identity)
                yield ToolInput(named, fields, raw=raw, patch=True)
        return
    if grok_calls.MCP in row.names or "__" in own:
        mcp = _mcp(own, raw)
        if mcp is not None:
            name, fields, key = mcp
            if any(finds(name) for finds in finders):
                yield ToolInput(name, fields, raw=raw, mcp_key=key)
            return
        if grok_calls.MCP in row.names:
            raise ValueError("expected an MCP tool name and an arguments object")
    for finds in finders:
        if names := row.matching(own, finds, windows=_WINDOWS):
            break
    else:
        return
    if (payload["hook_event_name"] == "PostToolUse" and "Bash" in row.names
            and isinstance(response := payload.get("tool_response"), dict)
            and response.get("exit_code") not in (None, 0)):
        return
    fields = _questions(_rename(raw, row.fields), row.question_fields)
    if "Agent" in row.names:
        fields = _agent_type(fields, grok_calls.EVENT_RENAMES["SubagentStart"])
    if own == "hashline_edit":
        fields = {"file_path": raw["file_path"]}
        edits = raw.get("edits")
        if isinstance(edits, list) and len(edits) == 1 and isinstance(edits[0], dict):
            if isinstance(content := edits[0].get("content"), str):
                fields["new_string"] = content
    for key in _PATH_FIELDS:
        if isinstance(path := fields.get(key), str):
            fields[key] = _absolute(path, cwd)
    yield ToolInput(names[0], fields, row=row, raw=raw)


def _event_input(event: str, payload: dict) -> dict:
    from moxi_loadout import grok_calls

    field = hook_calls.EVENT_FIELDS.get(event)
    if field is None:
        return payload
    value = payload.get("source" if field == "trigger" else field)
    if isinstance(value, str):
        return dict(payload, **{field: grok_calls.EVENT_RENAMES.get(event, {}).get(value, value)})
    return payload


def _matcher(matcher: str):
    if matcher in ("", "*"):
        return lambda name: True
    if (names := hook_calls.matcher_names(matcher)) is not None:
        return names.__contains__
    from moxi_loadout import patterns

    try:
        return patterns.Pattern(matcher).found_in
    except patterns.Unsure as exc:
        raise Refuse(f"Loadout could not translate the hook matcher {matcher}") from exc


def _denied(event: str, reason: str) -> dict:
    if event == "PreToolUse":
        return {"hookSpecificOutput": {"hookEventName": event, "permissionDecision": "deny",
                                       "permissionDecisionReason": reason}}
    return {"decision": "block", "reason": reason}


def _guard_crash(event: str, code: int, stderr: bytes) -> str:
    message = f"{event} hook exited with code {code}"
    lines = stderr.decode("utf-8", errors="replace").splitlines()
    last = lines[-1] if lines else ""
    if last and last != _GIT_BASH_TMP_WARNING:
        message += f": {last[:200]}"
    return message


def _answer(event: str, code: int, stdout: bytes, stderr: bytes, tool: ToolInput | None) -> dict:
    if code == 2:
        try:
            reason = stderr.decode("utf-8", errors="surrogatepass")
        except UnicodeDecodeError:
            reason = stderr.decode("utf-8", errors="replace")
        reason = reason.rstrip("\r\n")
        if event == "PreToolUse" or event in _EXIT_BLOCKS:
            return _denied(event, reason)
        if event == "PostToolUseFailure" and reason:
            return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": reason}}
        return {}
    if code or not stdout:
        return {}
    try:
        answer = json.loads(stdout)
    except (ValueError, UnicodeError):
        return {}
    if not isinstance(answer, dict):
        return {}
    if event in ("Notification", "PostCompact", "SessionEnd"):
        return {}
    if event == "PreToolUse" and tool is not None:
        return _pre_answer(answer, tool)
    return answer


def _pre_answer(answer: dict, tool: ToolInput) -> dict:
    specific = answer.get("hookSpecificOutput")
    if not isinstance(specific, dict):
        return answer
    decision = specific.get("permissionDecision")
    if decision == "defer":
        raise Refuse("The hook deferred its decision and Grok would let the call proceed")
    if "updatedInput" in specific and decision != "deny" and answer.get("decision") != "block":
        changed = specific["updatedInput"]
        if not isinstance(changed, dict):
            raise Refuse("The hook returned an updatedInput that is not an object")
        rewritten = tool.rewrite(changed)
        try:
            json.dumps(rewritten, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError as exc:
            raise Refuse("The hook returned an updatedInput with an incomplete Unicode character") from exc
        if tool.patch:
            # An identical projection needs no replacement of the patch.
            specific.pop("updatedInput")
        else:
            specific["updatedInput"] = rewritten
    return answer


def _permission(answer: dict) -> str | None:
    specific = answer.get("hookSpecificOutput")
    return specific.get("permissionDecision") if isinstance(specific, dict) else None


def _shell(command: str, env: dict) -> list[str]:
    if not _WINDOWS:
        return ["/bin/sh", "-c", command]
    import base64
    import shutil

    bash = env.get(_GIT_BASH_ENV)
    if bash and os.path.basename(bash).lower() in ("bash.exe", "sh.exe") and os.path.isfile(bash):
        return [bash, "-c", command]
    git = shutil.which("git.exe", path=env.get("PATH"))
    if git:
        bin_dir = os.path.dirname(git)
        git_dir = os.path.dirname(bin_dir)
        if os.path.basename(git_dir).lower() in ("mingw32", "mingw64"):
            git_dir = os.path.dirname(git_dir)
        bash = os.path.join(git_dir, "bin", "bash.exe")
        if os.path.isfile(bash):
            return [bash, "-c", command]
    encoding = ("[Console]::InputEncoding = [Console]::OutputEncoding = "
                "$OutputEncoding = [Text.UTF8Encoding]::new($false); ")
    encoded = base64.b64encode((encoding + command).encode("utf-16-le")).decode("ascii")
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]


def _run_command(argv: list[str], body: bytes, cwd: str, env: dict, timeout_s: float):
    import subprocess
    import time

    deadline = time.monotonic() + timeout_s
    pipes = dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
    if _WINDOWS:
        from moxi_loadout.hook_windows import windows_process

        with windows_process(argv, cwd=cwd, env=env, **pipes) as proc:
            return _collect(proc, body, deadline, timeout_s)
    else:
        import signal

        with subprocess.Popen(argv, cwd=cwd, env=env, start_new_session=True, **pipes) as proc:
            try:
                return _collect(proc, body, deadline, timeout_s)
            finally:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    if proc.poll() is None:
                        proc.kill()


def _collect(proc, body: bytes, deadline: float, timeout_s: float) -> tuple[int, bytes, bytes]:
    """Take the shell's result, including output already read from still-open pipes."""
    import threading
    import time

    stdout, stderr = bytearray(), bytearray()

    def send():
        try:
            with proc.stdin as fh:
                pending = memoryview(body)
                while pending:
                    pending = pending[fh.write(pending):]
        except (OSError, ValueError):
            pass  # A guard can exit without reading stdin.

    def receive(fh, output):
        try:
            while chunk := fh.read(65536):
                output.extend(chunk)
        except (OSError, ValueError):
            pass  # The runner closes the pipe if a descendant keeps it open.

    sender = threading.Thread(target=send, daemon=True)
    readers = [threading.Thread(target=receive, args=(fh, output), daemon=True)
               for fh, output in ((proc.stdout, stdout), (proc.stderr, stderr))]
    for thread in (*readers, sender):
        thread.start()
    code = proc.wait(timeout=min(timeout_s, max(0, deadline - time.monotonic())))
    drain_until = min(deadline, time.monotonic() + 1)
    for thread in readers:
        thread.join(timeout=max(0, drain_until - time.monotonic()))
    return code, bytes(stdout), bytes(stderr)


def hook_values(hook: dict, events=None) -> tuple[str, str, str, float]:
    """Read a table entry using the same defaults and checks as a live call. `events` are
    the harness's, Grok's by default."""
    if events is None:
        from moxi_loadout import grok_calls
        events = grok_calls.EVENTS
    event, command = hook["event"], hook["command"]
    matcher = hook.get("matcher") or ""
    timeout_s = hook.get("timeout")
    if timeout_s is None:
        timeout_s = default_timeout_s(event)
    if (not all(isinstance(value, str) for value in (event, command, matcher))
            or event not in events or not command or type(timeout_s) not in (int, float)
            or not 0 < timeout_s < float("inf")):
        raise ValueError("expected a command, event, matcher and positive timeout")
    return event, command, matcher, timeout_s


def hook_selectors(hook: dict, events=None) -> list[tuple[str, str]]:
    """Read the current selector and any selectors needed during a file update."""
    if events is None:
        from moxi_loadout import grok_calls
        events = grok_calls.EVENTS
    event, _, matcher, _ = hook_values(hook, events)
    selectors = [(event, matcher)]
    for previous in hook.get("previous", []):
        old_event, old_matcher = previous
        if old_event not in events or not isinstance(old_matcher, str):
            raise ValueError("expected a previous event and matcher")
        selectors.append((old_event, old_matcher))
    return selectors


def _run(table: str, hook: str, body: bytes) -> int:
    with open(table, encoding="utf-8") as fh:
        data = json.load(fh)["hooks"][hook]
    _, command, _, timeout_s = hook_values(data)
    payload = json.loads(body.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("expected a JSON object on stdin")
    event = payload["hook_event_name"]
    current, *previous = hook_selectors(data)
    # During a write, keep the tool name seen by the guard for already-covered calls.
    matchers = [matcher for selected, matcher in (*previous, current) if selected == event]
    if not matchers:
        return 0
    cwd = payload["cwd"]
    if not isinstance(cwd, str) or not os.path.isabs(cwd):
        raise ValueError("expected an absolute cwd")
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(_GROK_HOOK_PREFIX)}
    project_dir = payload.get("workspaceRoot") or env.get(_PROJECT_DIR_ENV) or cwd
    env[_PROJECT_DIR_ENV] = project_dir
    argv = _shell(command, env)
    if not any(key in payload for key in ("hookEventName", "sessionId", "workspaceRoot")):
        code, stdout, stderr = _run_command(argv, body, cwd, env, timeout_s)
        sys.stdout.buffer.write(stdout)
        sys.stderr.buffer.write(stderr)
        return code

    try:
        answer = _grok_answer(event, payload, cwd, env, argv, matchers, timeout_s)
    except Refuse as exc:
        answer = _denied(event, str(exc))
    _write_answer(answer)
    return 0


def _grok_answer(event: str, payload: dict, cwd: str, env: dict, argv: list[str],
                 matchers: list[str], timeout_s: float) -> dict:
    from subprocess import SubprocessError, TimeoutExpired
    import time

    if event == "Stop" and payload.get("reason") in ("shutdown", "channel_closed"):
        return {}
    if event == "PreToolUse" and payload.get("toolInputTruncated") is True:
        raise Refuse("Grok cut the tool input at 128 KiB. Send the input in smaller pieces.")
    payload = _event_input(event, payload)
    finders = [_matcher(matcher) for matcher in
               ([""] if event in hook_calls.NO_MATCHER else matchers)]

    deadline = time.monotonic() + timeout_s
    if event in hook_calls.TOOL_EVENTS:
        inputs = _tool_inputs(payload, finders, cwd)
    else:
        value = payload.get(hook_calls.EVENT_FIELDS.get(event), "")
        if not any(finds(value if isinstance(value, str) else "") for finds in finders):
            return {}
        inputs = (None,)

    answer = {}
    crash = None
    # Consume every patch header before running a guard so malformed patches cannot
    # leave an unchecked file after a valid one.
    for tool in list(inputs):
        call, call_dir = payload, cwd
        if tool is not None:
            call = dict(payload, tool_name=tool.name, tool_input=tool.fields)
            if payload.get("tool_name") == "Shell":
                if isinstance(work_dir := tool.fields.get("cwd"), str) and work_dir:
                    call_dir = work_dir
                    call = dict(call, cwd=call_dir)
        remaining_s = deadline - time.monotonic()
        try:
            if remaining_s <= 0:
                raise TimeoutExpired(argv, timeout_s)
            code, stdout, stderr = _run_command(
                argv, json.dumps(call).encode("utf-8"), call_dir, env, remaining_s)
        except (OSError, SubprocessError):
            if crash:
                break
            if _permission(answer) == "ask":
                return answer
            raise
        if code not in (0, 2):
            crash = crash or _guard_crash(event, code, stderr)
            continue
        part = _answer(event, code, stdout, stderr, tool)
        if (part.get("continue") is False or part.get("decision") == "block"
                or _permission(part) == "deny"):
            return part
        if part and (_permission(answer) != "ask" or _permission(part) == "ask"):
            answer = part
    if crash:
        if _permission(answer) == "ask":
            raise Refuse(_LIMIT_THEN_FAILURE)
        raise ValueError(crash)
    return answer


class MuseInput:
    """One of Muse's calls, or one part of an edit with several, as a guard gets it, with
    what is needed to put a changed input back under Muse's names."""

    def __init__(self, name: str, fields: dict, *, call=None, raw: dict, part: int | None = None,
                 call_dir: str = "", own: str = ""):
        self.own = own
        self.name = name
        self.fields = fields
        self.call = call
        self.raw = raw
        self.part = part
        self.call_dir = call_dir

    def changes(self, changed: dict) -> dict:
        """Muse's fields that `changed` sets otherwise than the guard was given them."""
        call = self.call
        if call is None:
            return {key: value for key, value in changed.items()
                    if self.fields.get(key, _ABSENT) != value}
        own_names = {claude: own for own, claude in call.fields.items()}
        lists = {claude: own for own, claude in call.lists.items()}
        out = {}
        for key, value in changed.items():
            if self.fields.get(key, _ABSENT) == value:
                continue
            if key in call.claude_only:
                raise Refuse(f"The hook changed {key}, which Muse's {self.own} has no "
                             "field for")
            if self.part is not None and key == "file_path":
                raise Refuse("The hook changed the file of one part of an edit")
            if key in lists and key not in own_names and not isinstance(value, list):
                out[lists[key]] = [value]
            else:
                out[own_names.get(key, key)] = value
        return out


_ABSENT = object()


def _muse_long(path: str) -> str:
    from moxi_loadout.muse_calls import LONG_PATH

    if not path.startswith(LONG_PATH):
        return path
    path = path[len(LONG_PATH):]
    return "\\\\" + path[4:] if path[:4].upper() == "UNC\\" else path


def _muse_inputs(payload: dict, finders: list, cwd: str, servers: dict):
    """The calls a guard is asked about for one of Muse's calls: none when the matcher means
    none, one for each part of an edit with several, else one."""
    from moxi_loadout import muse_calls

    own, raw = payload.get("tool_name"), payload.get("tool_input")
    if not isinstance(own, str) or not isinstance(raw, dict):
        raise ValueError("expected a tool name and an input object")
    if own.startswith("mcp__") and own.count("__") >= 2:
        name = next((name for name in muse_calls.mcp_names(own, servers)
                     if any(finds(name) for finds in finders)), None)
        if name is not None:
            yield MuseInput(name, raw, raw=raw)
        return
    call = muse_calls.CALLS.get(own)
    if call is None:
        if any(finds(own) for finds in finders):
            yield MuseInput(own, raw, raw=raw)
        return
    for finds in finders:
        if names := call.matching(own, finds, windows=_WINDOWS):
            break
    else:
        return
    call_dir = cwd
    if call.cwd_key and isinstance(work_dir := raw.get(call.cwd_key), str) and work_dir:
        call_dir = _muse_long(work_dir)
        if not os.path.isabs(call_dir):
            call_dir = _absolute(call_dir, cwd)
    base = {key: value for key, value in raw.items() if key != call.cwd_key}
    for own_list, claude in call.lists.items():
        value = base.get(own_list)
        if isinstance(value, list) and len(value) == 1 and isinstance(value[0], str):
            del base[own_list]
            base[claude] = value[0]
    fields = _rename(base, call.fields)
    for key in ("file_path", "path"):
        if isinstance(path := fields.get(key), str) and path:
            fields[key] = _absolute(path, cwd)
    parts = raw.get(call.parts) if call.parts else None
    if isinstance(parts, list):
        if not parts or not all(isinstance(part, dict) for part in parts):
            raise Refuse(f"A hook could not read the parts of Muse's {own} call")
        fields.pop(call.parts, None)
        for position, part in enumerate(parts):
            yield MuseInput(names[0], dict(fields, **_rename(part, call.fields)), call=call,
                            raw=raw, part=position, call_dir=call_dir, own=own)
        return
    yield MuseInput(names[0], fields, call=call, raw=raw, call_dir=call_dir, own=own)


def _muse_event_input(event: str, payload: dict) -> dict:
    from moxi_loadout import muse_calls

    field = hook_calls.EVENT_FIELDS.get(event)
    if event in ("SubagentStart", "SubagentStop"):
        payload = dict(payload)
        payload.setdefault("agent_id", payload.get(muse_calls.SUBAGENT_FIELD))
        return payload
    value = payload.get(field) if field else None
    if isinstance(value, str):
        return dict(payload, **{field: muse_calls.EVENT_RENAMES.get(event, {}).get(value, value)})
    return payload


def _muse_answer(event: str, payload: dict, cwd: str, env: dict, argv: list[str],
                 matchers: list[str], timeout_s: float, servers: dict) -> dict:
    """The guard's combined answer to one of Muse's calls."""
    import re
    import time
    from subprocess import SubprocessError, TimeoutExpired

    from moxi_loadout import muse_calls

    if event in ("SubagentStart", "SubagentStop") and not re.fullmatch(
            muse_calls.SUBAGENT_ID, str(payload.get(muse_calls.SUBAGENT_FIELD))):
        return {}   # one of Muse's own reviewers
    payload = _muse_event_input(event, payload)
    finders = [_matcher(matcher) for matcher in
               ([""] if event in hook_calls.NO_MATCHER else matchers)]
    deadline = time.monotonic() + timeout_s
    if event in hook_calls.TOOL_EVENTS:
        inputs = list(_muse_inputs(payload, finders, cwd, servers))
    else:
        value = payload.get(hook_calls.EVENT_FIELDS.get(event), "")
        if not any(finds(value if isinstance(value, str) else "") for finds in finders):
            return {}
        inputs = [None]
    if not inputs:
        return {}

    session_dir = cwd if os.path.isdir(cwd) else os.getcwd()
    asked, allowed, contexts, changed, last = None, None, [], {}, {}
    crash = None
    for tool in inputs:
        call, call_dir = payload, session_dir
        if tool is not None:
            call = dict(payload, tool_name=tool.name, tool_input=tool.fields)
            if tool.call_dir and tool.call_dir != cwd:
                call["cwd"] = tool.call_dir
                if os.path.isdir(tool.call_dir):
                    call_dir = tool.call_dir
        remaining_s = deadline - time.monotonic()
        try:
            if remaining_s <= 0:
                raise TimeoutExpired(argv, timeout_s)
            code, stdout, stderr = _run_command(
                argv, json.dumps(call).encode("utf-8"), call_dir, env, remaining_s)
        except (OSError, SubprocessError):
            if crash:
                break
            if asked is not None or changed:
                raise Refuse(_LIMIT_THEN_FAILURE) from None
            raise
        if code not in (0, 2):
            crash = crash or _guard_crash(event, code, stderr)
            continue
        part = _answer(event, code, stdout, stderr, None)
        if part.get("decision") == "block" or part.get("continue") is False:
            return part
        specific = part.get("hookSpecificOutput")
        specific = specific if isinstance(specific, dict) else {}
        if isinstance(context := specific.get("additionalContext"), str) and context:
            contexts.append(context)
        if event == "PermissionRequest" and isinstance(decision := specific.get("decision"), dict):
            if decision.get("behavior") == "deny":
                return part
        if event != "PreToolUse":
            last = part or last
            continue
        decision = specific.get("permissionDecision")
        if decision == "deny":
            return part
        if decision == "defer":
            raise Refuse("The hook deferred its decision, and Muse would let the call proceed")
        if decision == "ask" and asked is None:
            asked = specific.get("permissionDecisionReason") or ""
        if decision == "allow" and allowed is None:
            allowed = specific.get("permissionDecisionReason") or ""
        if "updatedInput" in specific:
            new = specific["updatedInput"]
            if not isinstance(new, dict):
                raise Refuse("The hook returned an updatedInput that is not an object")
            if tool is not None and (moved := tool.changes(new)):
                changed[tool.part] = moved
    if crash:
        if asked is not None or changed:
            raise Refuse(_LIMIT_THEN_FAILURE)
        raise ValueError(crash)
    if event != "PreToolUse":
        if contexts:
            last.setdefault("hookSpecificOutput", {})["additionalContext"] = "\n".join(contexts)
        return last
    specific = {"hookEventName": event}
    if asked is not None:
        specific |= {"permissionDecision": "ask", "permissionDecisionReason": asked}
    elif allowed is not None:
        specific |= {"permissionDecision": "allow", "permissionDecisionReason": allowed}
    if contexts:
        specific["additionalContext"] = "\n".join(contexts)
    if changed:
        specific["updatedInput"] = _muse_rewrite(inputs[0].raw, inputs[0].call, changed)
    return {"hookSpecificOutput": specific} if len(specific) > 1 else {}


def _muse_rewrite(raw: dict, call, changed: dict) -> dict:
    """Muse's whole input with each change laid over the call's own fields."""
    out = dict(raw)
    for position, moved in sorted(changed.items(), key=lambda item: item[0] or 0):
        if position is None:
            out.update(moved)
            continue
        parts = [dict(part) for part in out[call.parts]]
        moved = dict(moved)
        if "path" in moved:
            raise Refuse("The hook changed the file of one part of an edit")
        parts[position].update(moved)
        out[call.parts] = parts
    try:
        json.dumps(out, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError as exc:
        raise Refuse("The hook returned an updatedInput with an incomplete Unicode character") from exc
    return out


def _muse_limits(event: str, answer: dict, payload: dict) -> dict:
    """Translate limits that Muse would treat as permission to proceed."""
    stopped = answer.get("continue") is False
    specific = answer.get("hookSpecificOutput")
    specific = specific if isinstance(specific, dict) else {}
    if event == "UserPromptSubmit" and stopped and answer.get("decision") != "block":
        reason = answer.get("stopReason")
        answer = _denied(event, reason if isinstance(reason, str) and reason
                         else "The hook stopped the session")
    if event != "PreToolUse":
        return _muse_output(event, answer, specific)
    refusal = "A hook refused the call"
    if stopped:
        reason = answer.get("stopReason")
        return _denied(event, reason if isinstance(reason, str) and reason
                       else "The hook stopped the session")
    if answer.get("decision") == "block":
        reason = answer.get("reason")
        return _denied(event, reason if isinstance(reason, str) and reason else refusal)
    decision = specific.get("permissionDecision")
    reason = specific.get("permissionDecisionReason")
    reason = reason if isinstance(reason, str) else ""
    if decision == "deny":
        return _denied(event, reason or refusal)
    if decision == "ask":
        said = (reason or "The hook asks for approval").rstrip(".")
        if "updatedInput" in specific:
            return _denied(event, f"{said}. The hook changed the tool input while asking "
                                  "for approval, so loadout refuses the call.")
        if payload.get("permission_mode") != "default":
            return _denied(event, f"{said}. Muse lets an asked call through while "
                                  "approvals are off, so loadout refuses it.")
    if decision == "allow" and specific.get("additionalContext"):
        specific = {key: value for key, value in specific.items()
                    if key not in ("permissionDecision", "permissionDecisionReason")}
    return _muse_output(event, answer, specific)


def _muse_output(event: str, answer: dict, specific: dict) -> dict:
    """Build Muse's JSON without fields that can make it discard the entire answer."""
    from moxi_loadout import muse_calls

    top_fields, specific_fields = muse_calls.ANSWER_FIELDS[event]
    out = _muse_fields(answer, top_fields)
    if out.get("continue") is not False:
        out.pop("continue", None)
        out.pop("stopReason", None)
    if out.get("decision") != "block":
        out.pop("decision", None)
        out.pop("reason", None)
    fields = _muse_fields(specific, specific_fields)
    if (decision := fields.get("decision")) and decision.get("behavior") != "deny":
        # Only a bare allow is safe to forward. Removing a condition could widen permission.
        if (decision.get("behavior") != "allow"
                or specific["decision"].keys() != {"behavior"}
                or specific.keys() - {"decision", "hookEventName"}
                or answer.keys() - (top_fields.keys() | {"hookSpecificOutput"})
                or out):
            del fields["decision"]
    if fields:
        out["hookSpecificOutput"] = {"hookEventName": event, **fields}
    return out


def _muse_fields(data: dict, schema: dict) -> dict:
    """Pick fields of the expected types, including the fields inside a permission decision."""
    fields = {}
    for key, kind in schema.items():
        value = data.get(key)
        if isinstance(kind, dict):
            if isinstance(value, dict) and (nested := _muse_fields(value, kind)):
                fields[key] = nested
        elif isinstance(value, kind):
            fields[key] = value
    return fields


def _table_path(arg: str) -> str:
    """The table's path: plain where it is absolute, else base64url of its UTF-8 bytes, as a
    Windows entry writes it."""
    if os.path.isabs(arg):
        return arg
    import base64

    try:
        return base64.urlsafe_b64decode(arg + "=" * (-len(arg) % 4)).decode("utf-8")
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("expected an absolute or encoded table path") from exc


def _run_muse(table: str, hook: str, body: bytes) -> int:
    from moxi_loadout import muse_calls

    payload = json.loads(body.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("expected a JSON object on stdin")
    if payload.get("tool_name") == muse_calls.REVIEWER_TOOL:
        return 0
    if hook == muse_calls.RULES_HOOK and not _muse_shell(payload):
        return 0
    with open(_table_path(table), encoding="utf-8") as fh:
        data = json.load(fh)
    if hook == muse_calls.RULES_HOOK:
        _write_answer(_muse_rule_answer(payload, data.get("rules", {})))
        return 0
    line = data["muse"][hook]
    servers = data.get("muse_servers") or {}
    _, command, _, timeout_s = hook_values(line, muse_calls.EVENTS)
    event = payload["hook_event_name"]
    current, *previous = hook_selectors(line, muse_calls.EVENTS)
    matchers = [matcher for selected, matcher in (*previous, current) if selected == event]
    if not matchers:
        return 0
    cwd = payload["cwd"]
    if not isinstance(cwd, str) or not os.path.isabs(cwd := _muse_long(cwd)):
        raise ValueError("expected an absolute cwd")
    env = dict(os.environ)
    env[_PROJECT_DIR_ENV] = cwd
    argv = _shell(command, env)
    try:
        answer = _muse_answer(event, payload, cwd, env, argv, matchers, timeout_s, servers)
    except Refuse as exc:
        answer = _denied(event, str(exc))
    _write_answer(_muse_limits(event, answer, payload))
    return 0


def _muse_shell(payload: dict) -> bool:
    from moxi_loadout import muse_calls

    platform = "win32" if sys.platform == "win32" else "posix"
    return (payload.get("hook_event_name") == "PreToolUse"
            and payload.get("tool_name") in muse_calls.SHELLS[platform])


def _muse_rule_answer(payload: dict, rules: dict) -> dict:
    from moxi_loadout import muse_calls

    windows = sys.platform == "win32"
    _, _, input_tool = muse_calls.SHELLS["win32" if windows else "posix"]
    typed = payload["tool_name"] == input_tool
    text = payload["tool_input"]["chars" if typed else "command"]
    if not isinstance(text, str):
        raise ValueError("expected shell text")
    if not rules:
        return {}
    from moxi_loadout import shell_rules

    dialect = "powershell" if windows else "sh"
    found = shell_rules.decision(text, dialect, rules, typed=typed)
    if found is None:
        return {}
    action, name, prefix, unread = found
    event = "PreToolUse"
    reason = f"Loadout permission rule {name!r} says {action} for {' '.join(prefix)}."
    if unread:
        reason += " Loadout couldn't read the shell text."
    answer = {"hookSpecificOutput": {"hookEventName": event, "permissionDecision": action,
                                     "permissionDecisionReason": reason}}
    return _muse_limits(event, answer, payload)


class PiInput:
    """One of Pi's calls, or one part of an edit with several, as a guard gets it, with
    what is needed to put a changed input back under Pi's names."""

    def __init__(self, name: str, fields: dict, *, call=None, raw: dict,
                 part: int | None = None, own: str = ""):
        self.own = own
        self.name = name
        self.fields = fields
        self.call = call
        self.raw = raw
        self.part = part

    def changes(self, changed: dict) -> dict:
        """Pi's fields that `changed` sets otherwise than the guard was given them."""
        call = self.call
        if call is None:
            return {key: value for key, value in changed.items()
                    if self.fields.get(key, _ABSENT) != value}
        reverse = {claude: own for own, claude in call.fields.items()}
        reverse.update({name: name for name in call.keep})
        out = {}
        for key, value in changed.items():
            if self.fields.get(key, _ABSENT) == value:
                continue
            if self.part is not None:
                part_reverse = {claude: own for own, claude in call.part_fields.items()}
                if key == "file_path":
                    raise Refuse("The hook changed the file of one part of an edit")
                if key not in part_reverse:
                    raise Refuse(f"The hook changed {key}, which Pi's {self.own} edit "
                                 "part has no field for")
                out[part_reverse[key]] = value
            elif key not in reverse:
                raise Refuse(f"The hook changed {key}, which Pi's {self.own} has no "
                             "field for")
            else:
                out[reverse[key]] = value
        return out

    def replacement(self, changed: dict, fulls: dict) -> dict:
        """Pi's whole input built from the hooks' objects, not laid over the raw one.

        A field the hook omitted is gone, except a field with no Claude equivalent
        and a field the call cannot run without, which keep the raw values."""
        call = self.call
        if call is None:
            return dict(fulls[None]) if None in fulls else dict(changed)
        reverse = {claude: own for own, claude in call.fields.items()}
        reverse.update({name: name for name in call.keep})
        parts = self.raw.get(call.parts) if call.parts else None
        if isinstance(parts, list):
            part_reverse = {claude: own for own, claude in call.part_fields.items()}
            out: dict = {}
            for key, value in self.raw.items():
                if key == call.parts:
                    continue
                if key in call.fields or key in call.keep:
                    continue
                out[key] = value
            first = fulls.get(0, fulls.get(None, {}))
            for own, claude in call.fields.items():
                if claude in first:
                    out[own] = first[claude]
                elif own in self.raw:
                    out[own] = self.raw[own]
            new_parts = []
            for position, part in enumerate(parts):
                full = fulls.get(position)
                if full is None:
                    new_parts.append(dict(part))
                    continue
                if "file_path" in full and full["file_path"] != self.fields.get("file_path"):
                    raise Refuse("The hook changed the file of one part of an edit")
                built = {key: value for key, value in part.items()
                         if key not in call.part_fields}
                for key, value in full.items():
                    if key == "file_path":
                        continue
                    if key not in part_reverse:
                        raise Refuse(f"The hook changed {key}, which Pi's {self.own} "
                                     "edit part has no field for")
                    built[part_reverse[key]] = value
                new_parts.append(built)
            out[call.parts] = new_parts
            return out
        full = fulls.get(None, {})
        out = {}
        for key, value in full.items():
            if key not in reverse:
                raise Refuse(f"The hook changed {key}, which Pi's {self.own} has no "
                             "field for")
            out[reverse[key]] = value
        for key, value in self.raw.items():
            if key not in call.fields and key not in call.keep and key not in out:
                out[key] = value
        for claude, own in ((c, o) for o, c in call.fields.items()):
            if claude not in full and own in self.raw:
                out.setdefault(own, self.raw[own])
        if "command" in call.keep and "command" not in full and "command" in self.raw:
            out.setdefault("command", self.raw["command"])
        return out


def _pi_inputs(payload: dict, finders: list, cwd: str):
    """The calls a guard is asked about for one of Pi's calls: none when the matcher
    means none, one for each part of an edit with several, else one."""
    from moxi_loadout import pi_calls

    own, raw = payload.get("tool_name"), payload.get("tool_input")
    if not isinstance(own, str) or not isinstance(raw, dict):
        raise ValueError("expected a tool name and an input object")
    if own.startswith("mcp__"):
        if any(finds(own) for finds in finders):
            yield PiInput(own, raw, raw=raw, own=own)
        return
    call = pi_calls.CALLS.get(own)
    if call is None:
        if any(finds(own) for finds in finders):
            yield PiInput(own, raw, raw=raw, own=own)
        return
    for finds in finders:
        if names := call.matching(own, finds, windows=True):
            break
    else:
        return
    fields = {}
    for key in call.keep:
        if key in raw:
            fields[key] = raw[key]
    fields.update(_rename({key: raw[key] for key in call.fields if key in raw}, call.fields))
    if isinstance(path := fields.get("file_path"), str) and path:
        fields["file_path"] = _absolute(path, cwd)
    parts = raw.get(call.parts) if call.parts else None
    if isinstance(parts, list):
        if not parts or not all(isinstance(part, dict) for part in parts):
            raise Refuse(f"A hook could not read the parts of Pi's {own} call")
        for position, part in enumerate(parts):
            yield PiInput(names[0], dict(fields, **_rename(
                {key: part[key] for key in call.part_fields if key in part},
                call.part_fields)), call=call, raw=raw, part=position, own=own)
        return
    yield PiInput(names[0], fields, call=call, raw=raw, own=own)


def _pi_event_value(event: str, payload: dict) -> str:
    from moxi_loadout import pi_calls

    value = payload.get("value")
    if not isinstance(value, str):
        return ""
    return pi_calls.EVENT_RENAMES.get(event, {}).get(value, value)


def _pi_guard_payload(event: str, payload: dict, cwd: str, tool) -> dict:
    call = {"session_id": payload.get("session_id"), "transcript_path": payload.get("transcript_path"),
            "cwd": cwd, "hook_event_name": event}
    if tool is not None:
        call.update(tool_name=tool.name, tool_input=tool.fields,
                    tool_use_id=payload.get("tool_use_id"))
        if event in ("PostToolUse", "PostToolUseFailure"):
            call["tool_response"] = payload.get("content")
    elif event == "UserPromptSubmit":
        call["prompt"] = payload.get("text") if isinstance(payload.get("text"), str) else ""
    elif event == "Stop":
        call["stop_hook_active"] = payload.get("stop_hook_active") is True
    else:
        field = hook_calls.EVENT_FIELDS.get(event)
        if field:
            call[field] = _pi_event_value(event, payload)
    return call


def _pi_answer(event: str, payload: dict, cwd: str, env: dict, argv: list[str],
               matchers: list[str], timeout_s: float) -> dict:
    """The guard's combined answer to one of Pi's events, in Claude's terms."""
    import time
    from subprocess import SubprocessError, TimeoutExpired

    from moxi_loadout import patterns

    try:
        finders = [_matcher(matcher) for matcher in
                   ([""] if event in hook_calls.NO_MATCHER else matchers)]
    except patterns.Unreadable as exc:
        raise Refuse(f"Loadout could not translate the hook matcher: {exc}") from exc
    if event in hook_calls.TOOL_EVENTS:
        inputs = list(_pi_inputs(payload, finders, cwd))
    else:
        field = hook_calls.EVENT_FIELDS.get(event)
        value = _pi_event_value(event, payload) if field else ""
        if field and not any(finds(value) for finds in finders):
            return {}
        inputs = [None]
    if not inputs:
        return {}
    session_dir = payload.get("session_dir")
    run_dir = next((place for place in (cwd, session_dir) if isinstance(place, str)
                    and os.path.isdir(place)), os.getcwd())
    deadline = time.monotonic() + timeout_s
    asked, contexts, changed, fulls, last = None, [], {}, {}, {}
    crash = None
    for tool in inputs:
        call = _pi_guard_payload(event, payload, cwd, tool)
        remaining_s = deadline - time.monotonic()
        try:
            if remaining_s <= 0:
                raise TimeoutExpired(argv, timeout_s)
            code, stdout, stderr = _run_command(
                argv, json.dumps(call).encode("utf-8"), run_dir, env, remaining_s)
        except (OSError, SubprocessError):
            if crash:
                break
            if asked is not None or changed:
                raise Refuse(_LIMIT_THEN_FAILURE) from None
            raise
        if code not in (0, 2):
            crash = crash or _guard_crash(event, code, stderr)
            continue
        part = _answer(event, code, stdout, stderr, None)
        if not part and code == 0 and event in ("SessionStart", "UserPromptSubmit"):
            try:
                json.loads(stdout)
            except (ValueError, UnicodeError):
                plain = stdout.decode("utf-8", errors="replace").strip()
                if plain:
                    part = {"hookSpecificOutput": {"hookEventName": event,
                                                   "additionalContext": plain}}
        if part.get("decision") == "block" or part.get("continue") is False:
            return part
        specific = part.get("hookSpecificOutput")
        specific = specific if isinstance(specific, dict) else {}
        if isinstance(context := specific.get("additionalContext"), str) and context:
            contexts.append(context)
        if event != "PreToolUse":
            if part:
                last = part
            continue
        decision = specific.get("permissionDecision")
        if decision == "deny":
            return part
        if decision == "defer":
            raise Refuse("The hook deferred its decision, and Pi would let the call proceed")
        if decision == "ask" and asked is None:
            asked = specific.get("permissionDecisionReason") or ""
        if "updatedInput" in specific:
            new = specific["updatedInput"]
            if not isinstance(new, dict):
                raise Refuse("The hook returned an updatedInput that is not an object")
            if tool is not None:
                changed[tool.part] = tool.changes(new)
                fulls[tool.part] = new
    if crash:
        if asked is not None or changed:
            raise Refuse(_LIMIT_THEN_FAILURE)
        raise ValueError(crash)
    if event != "PreToolUse":
        if contexts:
            last.setdefault("hookSpecificOutput", {})["additionalContext"] = "\n".join(contexts)
        return last
    specific = {"hookEventName": event}
    if asked is not None:
        specific |= {"permissionDecision": "ask", "permissionDecisionReason": asked}
    if contexts:
        specific["additionalContext"] = "\n".join(contexts)
    if changed:
        specific["updatedInput"] = _pi_rewrite(inputs[0], changed, fulls)
    return {"hookSpecificOutput": specific} if len(specific) > 1 else {}


def _pi_rewrite(first, changed: dict, fulls: dict) -> dict:
    """Pi's whole input built from the hooks' objects by `PiInput.replacement`."""
    out = first.replacement(changed, fulls)
    try:
        json.dumps(out, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError as exc:
        raise Refuse("The hook returned an updatedInput with an incomplete Unicode "
                     "character") from exc
    return out


def _pi_form(event: str, answer: dict) -> dict:
    """Loadout's own answer form for Pi's extension, built from known fields alone."""
    from moxi_loadout import pi_calls

    allowed = pi_calls.ANSWER_FIELDS[event]
    specific = answer.get("hookSpecificOutput")
    specific = specific if isinstance(specific, dict) else {}
    out: dict = {}
    reason = answer.get("reason") or specific.get("permissionDecisionReason") or ""
    if answer.get("continue") is False:
        reason = answer.get("stopReason") or reason or "The hook stopped the session"
        if event == "PreToolUse":
            return {"decision": "deny", "reason": str(reason)}
        if event in ("Stop", "UserPromptSubmit", "PreCompact"):
            return {"reason": str(reason)}
        if isinstance(reason, str) and reason:
            out["additionalContext"] = reason
    if answer.get("decision") == "block":
        if event == "PreToolUse":
            return {"decision": "deny", "reason": str(reason or "A hook refused the call")}
        if event in ("Stop", "UserPromptSubmit", "PreCompact"):
            return {"reason": str(reason or "A hook refused it")}
        if isinstance(reason, str) and reason:
            out["additionalContext"] = reason
    decision = specific.get("permissionDecision")
    if event == "PreToolUse" and decision == "deny":
        return {"decision": "deny", "reason": str(reason or "A hook refused the call")}
    if event == "PreToolUse" and decision == "ask":
        said = str(reason or "The hook asks for approval").rstrip(".")
        if "updatedInput" in specific:
            return {"decision": "deny",
                    "reason": f"{said}. The hook changed the tool input while asking "
                              "for approval, so loadout refuses the call."}
        out["decision"] = "ask"
        out["reason"] = said
    if isinstance(context := specific.get("additionalContext"), str) and context:
        out["additionalContext"] = context
    if event == "PreToolUse" and isinstance(specific.get("updatedInput"), dict):
        out["updatedInput"] = specific["updatedInput"]
    for key in ("updatedToolOutput", "updatedMCPToolOutput"):
        if key in specific and isinstance(specific[key], str):
            out["updatedToolOutput"] = specific[key]
    return {key: value for key, value in out.items() if key in allowed}


def _run_pi(table: str, hook: str, body: bytes) -> int:
    from moxi_loadout import pi_calls

    payload = json.loads(body.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("expected a JSON object on stdin")
    with open(_table_path(table), encoding="utf-8") as fh:
        data = json.load(fh)
    if hook == pi_calls.RULES_HOOK:
        if payload.get("tool_name") not in pi_calls.SHELLS:
            return 0
        # Pi's rules stand apart from Muse's in the shared table. A table written
        # before the split, with no Muse hooks in it, holds Pi's under Muse's key.
        rules = data.get("pi_rules")
        if rules is None and not data.get("muse"):
            rules = data.get("rules", {})
        _write_answer(_pi_rule_answer(payload, rules or {}))
        return 0
    line = data["pi"][hook]
    _, command, _, timeout_s = hook_values(line, pi_calls.EVENTS)
    if line["event"] == "SessionEnd":
        timeout_s = min(timeout_s, default_timeout_s("SessionEnd"))
    # An extension that started before an update still dispatches the event its
    # descriptor names; the table line's previous selectors keep that event working.
    event = payload.get("hook_event_name")
    if event not in pi_calls.EVENTS:
        event = line["event"]
    current, *previous = hook_selectors(line, pi_calls.EVENTS)
    matchers = [matcher for selected, matcher in (*previous, current) if selected == event]
    if not matchers:
        return 0
    cwd = payload.get("cwd")
    if not isinstance(cwd, str) or not os.path.isabs(cwd):
        cwd = os.getcwd()
    env = dict(os.environ)
    env[_PROJECT_DIR_ENV] = cwd
    argv = _shell(command, env)
    try:
        answer = _pi_answer(event, payload, cwd, env, argv, matchers, timeout_s)
    except Refuse as exc:
        if event == "PreToolUse":
            _write_answer({"decision": "deny", "reason": str(exc)})
            return 0
        if event in ("PreCompact", "Stop", "UserPromptSubmit"):
            _write_answer({"reason": str(exc)})
            return 0
        raise ValueError(str(exc)) from None
    _write_answer(_pi_form(event, answer))
    return 0


def _pi_rule_answer(payload: dict, rules: dict) -> dict:
    if not rules:
        return {}
    raw = payload.get("tool_input")
    text = raw.get("command") if isinstance(raw, dict) else None
    if not isinstance(text, str):
        raise ValueError("expected shell text")
    from moxi_loadout import shell_rules

    dialect = "powershell" if payload.get("tool_name") == "powershell" else "sh"
    found = shell_rules.decision(text, dialect, rules, typed=False)
    if found is None:
        return {}
    action, name, prefix, unread = found
    reason = f"Loadout permission rule {name!r} says {action} for {' '.join(prefix)}."
    if unread:
        reason += " Loadout couldn't read the shell text."
    return {"decision": action, "reason": reason}


def _write_answer(answer: dict) -> None:
    if answer:
        text = json.dumps(answer, ensure_ascii=False)
        try:
            body = text.encode("utf-8")
        except UnicodeEncodeError:
            import re

            body = re.sub(r"[\ud800-\udfff]", "\ufffd", text).encode("utf-8")
        sys.stdout.buffer.write(body + b"\n")


def main() -> int:
    """Read one hook call from stdin and give its answer to the harness."""
    from subprocess import SubprocessError

    try:
        harness = sys.argv[1] if len(sys.argv) == 4 else ""
        if harness == "antigravity":
            from moxi_loadout.antigravity_runner import run
        elif harness == "pi":
            run = _run_pi
        elif harness == "grok" or harness == "muse":
            run = _run_muse if harness == "muse" else _run
        else:
            raise ValueError("usage: moxi-loadout-hook antigravity|grok|muse|pi "
                             "<table> <hook name>")
        return run(sys.argv[2], sys.argv[3], sys.stdin.buffer.read())
    except (KeyError, OSError, SubprocessError, TypeError, ValueError) as exc:
        line = " ".join(str(exc).splitlines())
        sys.stderr.buffer.write(f"moxi-loadout-hook: {line}\n".encode("utf-8", errors="replace"))
        return 1
