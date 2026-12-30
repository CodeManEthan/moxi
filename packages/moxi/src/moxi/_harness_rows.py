"""The harnesses the core ships, one row each, as plain data.

`moxi.harnesses` reads these rows and joins the `harnesses` setting's to them; the
terminal record takes its harness home variables from them with no config read. This
module imports nothing, so the record step and the light paths may read it.

Each row holds `name`, `display_name`, `programs` (the bare process names the agent
test reads), `own_dir_env` (the variable that moves the harness's own folder; "" for
none), `own_dir` (that folder when the variable is unset or empty, as written; "" for
none), `config_dir` (the folder it reads a person's own files from, as written: skills,
agents, rules and the like; "" where that is its own folder; a leading
`$XDG_CONFIG_HOME/` is that variable's folder, else `~/.config`, on every system),
`tool_marks` (variables the harness sets in the environment of every command
its tools run), `accounts` (whether one variable, its `own_dir_env`, moves both its
transcripts and its sign-in, so that it can have several accounts in the core setting
`accounts`) and `signin_status` (the command that says whether its folder is signed in,
or None: `args` after the program, and the JSON fields of its answer that hold whether
it is signed in, its tier, its provider's plan id and, as `who`, the field that names
the signed-in account, which a row whose answer names nobody leaves out). An empty cell
is a fact no one has seen yet. Antigravity's row means the agy CLI, named by its program `agy` alone.
"""

ROWS = (
    {"name": "claude", "display_name": "Claude Code", "programs": ("claude",),
     "own_dir_env": "CLAUDE_CONFIG_DIR", "own_dir": "~/.claude", "config_dir": "",
     "tool_marks": ("CLAUDECODE",), "accounts": True,
     "signin_status": {"args": ("auth", "status"), "signed_in": "loggedIn",
                       "tier": "subscriptionType", "plan_id": "planTier",
                       "who": "email"}},
    {"name": "codex", "display_name": "Codex", "programs": ("codex",),
     "own_dir_env": "CODEX_HOME", "own_dir": "~/.codex", "config_dir": "",
     "tool_marks": ("CODEX_CI", "CODEX_SESSION_ID", "CODEX_THREAD_ID"), "accounts": True,
     "signin_status": None},
    {"name": "copilot", "display_name": "Copilot CLI", "programs": ("copilot",),
     "own_dir_env": "COPILOT_HOME", "own_dir": "~/.copilot", "config_dir": "",
     "tool_marks": (), "accounts": False,
     "signin_status": None},
    {"name": "opencode", "display_name": "OpenCode", "programs": ("opencode",),
     "own_dir_env": "OPENCODE_CONFIG_DIR", "own_dir": "",
     "config_dir": "$XDG_CONFIG_HOME/opencode",
     "tool_marks": ("OPENCODE", "OPENCODE_PID"), "accounts": False,
     "signin_status": None},
    {"name": "grok", "display_name": "Grok Build", "programs": ("grok",),
     "own_dir_env": "GROK_HOME", "own_dir": "~/.grok", "config_dir": "",
     "tool_marks": ("GROK_AGENT", "GROK_SESSION_ID"), "accounts": False,
     "signin_status": None},
    {"name": "muse", "display_name": "Muse Code", "programs": ("muse",),
     "own_dir_env": "", "own_dir": "", "config_dir": "$XDG_CONFIG_HOME/muse",
     "tool_marks": ("MUSE_SESSION_ID", "MUSE_THREAD_ID", "MUSE_TOOL_USE_ID"),
     "accounts": False, "signin_status": None},
    {"name": "antigravity", "display_name": "Antigravity", "programs": ("agy",),
     "own_dir_env": "", "own_dir": "~/.gemini/antigravity-cli",
     "config_dir": "~/.gemini/config", "tool_marks": (), "accounts": False,
     "signin_status": None},
    {"name": "pi", "display_name": "Pi", "programs": ("pi",),
     "own_dir_env": "PI_CODING_AGENT_DIR", "own_dir": "~/.pi/agent", "config_dir": "",
     "tool_marks": ("PI_CODING_AGENT", "PI_SESSION_ID", "PI_SESSION_FILE"),
     "accounts": False, "signin_status": None},
)
