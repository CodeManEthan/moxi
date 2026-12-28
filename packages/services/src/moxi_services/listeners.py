"""Register services' session events with turns."""

_SHELL_TOOLS = ("Bash", "PowerShell")


def is_background_shell(harness, tool, tool_input) -> bool:
    if harness != "claude" or tool not in _SHELL_TOOLS or not tool_input:
        return False
    flag = tool_input.get("run_in_background")
    return flag is True or (isinstance(flag, str) and flag.strip().lower() == "true")


def on_tool_ran(event) -> None:
    if (not event.session_id or event.point != "after"
            or not is_background_shell(event.harness, event.tool, event.tool_input)):
        return
    from .background_shell import mark_reminded

    mark_reminded(event.session_id, event.env)


LISTENERS = (
    (("after-tool",), "moxi_services.listeners:on_tool_ran", {"tools": _SHELL_TOOLS}),
    (("gone", "ready"), "moxi_services.background_shell:on_session_cycle"),
)

__all__ = ["LISTENERS"]
