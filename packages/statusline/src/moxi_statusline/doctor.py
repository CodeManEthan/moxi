"""statusline's doctor rows, which `moxi doctor` shows for the module.

- `command`: the command of Claude Code's `statusLine` resolves to an executable. Moxi's
  line must name a render that is there (a `fail` when it isn't: an upgrade or a moved
  environment left the setting behind; `moxi statusline use` points it at this one). On
  Windows it must also be written for the shell Claude Code runs it with now (Git Bash
  or PowerShell, `shell.find`): installing or removing Git for Windows after the line
  was written breaks it with no sign, a `warn`. A
  user's own line is checked by its first word, a path or a command on PATH, and a `warn`
  when it doesn't resolve. No line, or a settings file that can't be read, is said and
  is no failure of statusline's.
- `bytecode`: each module a render of the configured line loads (`RENDER_IMPORTS`, and
  each shown segment's announcement and closure) has a current `.pyc`. Without one, every
  render compiles it again in memory. A `warn`; `moxi install statusline` compiles them.
- `sample render`: one render of the sample input by the real command, timed against the
  module's `BUDGETS` `hook_ms`, a multiple of the start time of `python -I -c pass` here.
  A `warn` above the budget, or a `fail` if the render cannot start or times out.
- `show`: each module item of `show` has a segment behind it: the module is present and
  announces a `SEGMENT`. A `warn` naming the items that show nothing.
- `module names`: no installed module is named like a base field, which the line would
  show in its place. A `warn` naming each.
"""

from moxi import modules
from moxi.config import ConfigError
from moxi.doctor import Row

from . import module as announcement
from .fields import RESERVED

MODULE = "statusline"
_NOT_INSTALLED = "not installed"
_NO_SEGMENT = "no status line segment"


def rows() -> list[Row]:
    """Every row, in the order above."""
    from . import settings

    out = []
    try:
        show = list(settings.load()["show"])
    except ConfigError as exc:
        show = list(settings.schema().keys["show"].default)
        out.append(Row(MODULE, "config", "warn",
                       f"{exc}; the rows below read the default show",
                       problem="Moxi could not load the status line settings",
                       fix_words="Check the status line settings and correct the reported error",
                       fix_command=["moxi", "config", MODULE, "check"]))
    items = [item for item in show if item not in RESERVED]
    out.insert(0, command_row())
    out.append(bytecode_row(items))
    out.append(sample_row())
    out.append(show_row(items))
    out.append(names_row())
    return out


def command_row() -> Row:
    import os
    import shlex

    from moxi import paths
    from moxi.harnessfile import Refused

    from . import switch

    try:
        doc = switch.read()
    except Refused as exc:
        return Row(MODULE, "command", "warn", f"{exc}; its status line can't be checked",
                   problem="Moxi could not read Claude Code's settings to check the status line",
                   fix_words="Fix the reported error and check the status line again")
    current = doc.data.get(switch.KEY)
    if current is None:
        return Row(MODULE, "command", "ok", "Claude Code sets no status line",
                   "moxi statusline use")
    command = switch.command_of(current)
    if command is None:
        return Row(MODULE, "command", "warn",
                   f"Claude Code's statusLine in {doc.path} has no command",
                   problem="Claude Code's status line has no command to run",
                   fix_words="Set a command for the status line in Claude Code's settings")
    path = switch.moxis_path(current)
    if path is not None:
        if not (os.path.isfile(path) and os.access(path, os.X_OK)):
            return Row(MODULE, "command", "fail",
                       f"Claude Code's status line runs {path}, which is not an "
                       f"executable here",
                       problem="Claude Code cannot run the Moxi status line at its configured path",
                       fix_words="Point Claude Code at the current Moxi status line",
                       fix_command=["moxi", MODULE, "use"])
        try:
            here = switch.render_path()
        except FileNotFoundError:
            here = None
        if here is not None and os.path.realpath(here) != os.path.realpath(path):
            return Row(MODULE, "command", "warn",
                       f"Claude Code's status line runs another environment's render, "
                       f"{path}",
                       problem="Claude Code's status line runs from a different Moxi installation",
                       fix_words="Point Claude Code at the current Moxi status line",
                       fix_command=["moxi", MODULE, "use"])
        if switch._WINDOWS and command != switch.render_command(path):
            from . import shell

            kind = shell.find().kind
            return Row(MODULE, "command", "warn",
                       f"Claude Code's status line runs {path} in a form written for "
                       f"another shell than the one it runs a line with here ({kind}), "
                       f"so the line shows nothing",
                       problem="The status line command is written for a different shell",
                       fix_words="Rewrite Moxi's status line command for Claude Code's current shell",
                       fix_command=["moxi", MODULE, "use"])
        return Row(MODULE, "command", "ok", f"Moxi's line, {path}")
    try:
        words = shlex.split(command)
    except ValueError:
        words = command.split()
    first = words[0] if words else command
    if os.sep in first or (os.altsep and os.altsep in first):
        found = os.path.expanduser(first)
        found = found if os.path.isfile(found) and os.access(found, os.X_OK) else None
    else:
        found = paths.which(first)
    if found is None:
        return Row(MODULE, "command", "warn",
                   f"Claude Code's status line is your own, and its command's first word, "
                   f"{first}, doesn't resolve to an executable",
                   problem="Moxi could not find the program your custom status line runs",
                   fix_words="Point the status line command in Claude Code's settings "
                             "at an executable program")
    return Row(MODULE, "command", "ok", f"your own line; {first} resolves to {found}")


def bytecode_row(items: list[str]) -> Row:
    from .compile import current, render_sources, segment_sources
    from .render import RENDER_IMPORTS

    sources = render_sources(RENDER_IMPORTS)
    for item in items:
        for path in segment_sources(item):
            sources.setdefault(path, path)
    stale = [name for name, path in sources.items() if not current(path)]
    if not stale:
        return Row(MODULE, "bytecode", "ok",
                   f"current for the {len(sources)} modules a render loads")
    shown = ", ".join(stale[:5]) + (f" and {len(stale) - 5} more" if len(stale) > 5 else "")
    return Row(MODULE, "bytecode", "warn",
               f"no current .pyc for {len(stale)} of the {len(sources)} modules a render "
               f"loads ({shown}), so each render compiles them again",
               problem="The status line recompiles some of its code each time it runs",
               fix_words="Install statusline to compile the code it loads",
               fix_command=["moxi", "install", MODULE])


def sample_row(floor=None) -> Row:
    """One render of the sample input, timed against the budget. `floor` is the start
    time of `python -I -c pass` in ms (default: the doctor's measure)."""
    from . import sample
    from .preview import PreviewError, PreviewTimedOut, render

    try:
        done = render(sample.payload())
    except PreviewTimedOut as exc:
        return Row(MODULE, "sample render", "fail", str(exc),
                   problem="The sample status line render did not finish in time",
                   fix_words="Preview the status line again when the machine is quiet",
                   fix_command=["moxi", MODULE, "preview"])
    except PreviewError as exc:
        return Row(MODULE, "sample render", "fail", str(exc),
                   problem="Moxi could not start the status line render",
                   fix_words="Reinstall the moxi-statusline package with the tool that installed "
                             "Moxi to restore the render script in this environment. If the error "
                             "reports a permission problem, restore permission to run the script")
    if floor is None:
        from moxi.doctor import floor_ms

        floor = floor_ms()
    multiple = announcement.BUDGETS["hook_ms"]
    budget = multiple * floor
    detail = (f"{done.ms:.1f} ms; the budget is {budget:.1f} ms ({multiple:g} times the "
              f"{floor:.1f} ms start of python -I -c pass)")
    if done.ms > budget:
        return Row(MODULE, "sample render", "warn",
                   detail + "; a busy machine runs it slower, so check again when it is "
                   "quiet",
                   problem="The status line took longer than expected to render the sample",
                   fix_words="Preview the status line again when the machine is quiet",
                   fix_command=["moxi", MODULE, "preview"])
    return Row(MODULE, "sample render", "ok", detail)


def nothing_behind(items: list[str]) -> list[str]:
    """Each module item of `items` that shows nothing, with why: `cache (not
    installed)`, `alpha (no status line segment)`."""
    return [detail for _, detail in _show_issues(items)]


def _show_issues(items: list[str]) -> list[tuple[str, str]]:
    """The reason and detail for each item that shows nothing, in show order."""
    issues = []
    for item in items:
        if item in RESERVED:
            continue
        found = modules.announced(item)
        if found.state != modules.PRESENT:
            reason = _NOT_INSTALLED
        elif not found.segment:
            reason = _NO_SEGMENT
        else:
            continue
        issues.append((reason, f"{item} ({reason})"))
    return issues


def clashes() -> list[str]:
    """The installed modules named like a base field."""
    return sorted({entry.name for entry in modules.installed() if entry.name in RESERVED})


def show_row(items: list[str]) -> Row:
    issues = _show_issues(items)
    if not issues:
        return Row(MODULE, "show", "ok", "every module item in show has a segment")
    reasons = {reason for reason, _ in issues}
    detail = "these items show nothing: " + ", ".join(detail for _, detail in issues)
    if reasons == {_NOT_INSTALLED}:
        return Row(MODULE, "show", "warn", detail,
                   problem="Some configured status line items name modules that are missing or "
                           "cannot load",
                   fix_words="Install missing modules or repair broken ones if they provide segments "
                             "you want, or pass the items you want to keep as a TOML list to "
                             "moxi config set statusline show")
    if reasons == {_NO_SEGMENT}:
        return Row(MODULE, "show", "warn", detail,
                   problem="Some configured status line items have no segment to display",
                   fix_words="Pass the items you want to keep as a TOML list to "
                             "moxi config set statusline show")
    return Row(MODULE, "show", "warn", detail,
               problem="Some status line items name unavailable modules and others name modules "
                       "with no segment",
               fix_words="Install or repair modules for the segments you want, then use moxi config "
                         "set statusline show with a TOML list that leaves out the named items that "
                         "still show nothing")


def names_row() -> Row:
    clash = clashes()
    if not clash:
        return Row(MODULE, "module names", "ok", "no installed module is named like a "
                   "base field")
    return Row(MODULE, "module names", "warn",
               f"installed modules named like a base field, which the line shows in their "
               f"place: {', '.join(clash)}",
               problem="A built-in status line item hides a module with the same name",
               fix_words="If you maintain the module, give it a name that differs "
                         "from the built-in items")
