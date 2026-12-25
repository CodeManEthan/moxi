"""The harnesses usage reads, named once.

`SESSIONS` names the harnesses whose session records usage reads, in the order it asks
them and lists them. `LIMITS` names those whose plan-limit readings it reads. Every list
of harnesses in usage is one of these two: the CLI's `--harness` choices, the page's
query values, the connector's, the reports' and the context's checks, and the latches of
the stop and the warn-at marks. The page's web code keeps a copy of each in
`harnesses.ts`, which a test holds equal to these. A harness usage gets a reader for is
added here, and nowhere else.

This module imports nothing, so the warn-at listener and the stop guard read it at no
cost.
"""

from __future__ import annotations

CLAUDE = "claude"
CODEX = "codex"
OPENCODE = "opencode"
MUSE = "muse"
GROK = "grok"
ANTIGRAVITY = "antigravity"
PI = "pi"
COPILOT = "copilot"

#: The harnesses whose sessions usage reads, in the order it asks and lists them.
SESSIONS = (CLAUDE, CODEX, OPENCODE, MUSE, GROK, ANTIGRAVITY, PI, COPILOT)
#: The harnesses whose plan limits usage reads, in the order it lists them.
LIMITS = (CLAUDE, CODEX, MUSE, GROK, ANTIGRAVITY)

__all__ = [
    "ANTIGRAVITY",
    "CLAUDE",
    "CODEX",
    "COPILOT",
    "GROK",
    "LIMITS",
    "MUSE",
    "OPENCODE",
    "PI",
    "SESSIONS",
]
