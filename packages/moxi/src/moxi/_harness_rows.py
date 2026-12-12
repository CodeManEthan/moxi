"""The harnesses the core ships, one row each, as plain data.

`moxi.harnesses` reads these rows and joins the `harnesses` setting's to them; the
terminal record takes its harness home variables from them with no config read. This
module imports nothing, so the record step and the light paths may read it.

Each row holds `name`, `display_name`, `programs` (the bare process names the agent
test reads), `own_dir_env` (the variable that moves the harness's own folder; "" for
none), `own_dir` (that folder when the variable is unset or empty, as written; "" for
none) and `tool_marks` (variables the harness sets in the environment of every command
its tools run). An empty cell is a fact no one has seen yet. Antigravity's row means the
agy CLI, named by its program `agy` alone.
"""

ROWS = (
    {"name": "claude", "display_name": "Claude Code", "programs": ("claude",),
     "own_dir_env": "CLAUDE_CONFIG_DIR", "own_dir": "~/.claude",
     "tool_marks": ("CLAUDECODE",)},
    {"name": "codex", "display_name": "Codex", "programs": ("codex",),
     "own_dir_env": "CODEX_HOME", "own_dir": "~/.codex",
     "tool_marks": ("CODEX_CI", "CODEX_SESSION_ID", "CODEX_THREAD_ID")},
    {"name": "opencode", "display_name": "OpenCode", "programs": ("opencode",),
     "own_dir_env": "OPENCODE_CONFIG_DIR", "own_dir": "",
     "tool_marks": ("OPENCODE", "OPENCODE_PID")},
    {"name": "grok", "display_name": "Grok Build", "programs": ("grok",),
     "own_dir_env": "GROK_HOME", "own_dir": "~/.grok",
     "tool_marks": ("GROK_AGENT", "GROK_SESSION_ID")},
    {"name": "muse", "display_name": "Muse Code", "programs": ("muse",),
     "own_dir_env": "", "own_dir": "",
     "tool_marks": ("MUSE_SESSION_ID", "MUSE_THREAD_ID", "MUSE_TOOL_USE_ID")},
    {"name": "antigravity", "display_name": "Antigravity", "programs": ("agy",),
     "own_dir_env": "", "own_dir": "", "tool_marks": ()},
    {"name": "pi", "display_name": "Pi", "programs": ("pi",),
     "own_dir_env": "PI_CODING_AGENT_DIR", "own_dir": "~/.pi/agent",
     "tool_marks": ("PI_CODING_AGENT", "PI_SESSION_ID", "PI_SESSION_FILE")},
)
