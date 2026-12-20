"""cloud's registration with turns for session events (the `moxi.turns.listeners`
group).

Standard library only, and it imports nothing else of cloud: turns' endpoint reads this
module when it starts, and imports the function at its first ask.

The `after-tool` row names Claude Code's `RemoteTrigger` in its `tools` option, so each
`RemoteTrigger` call's event carries the call's input and the tool's whole result.
`moxi_cloud.ledger.on_tool` writes the triggers it finds there into the trigger ledger.
The `ready` and `turn` row starts the notes watcher after a session start or turn.
"""

#: Claude Code's tool whose calls feed the trigger ledger.
LEDGER_TOOL = "RemoteTrigger"

LISTENERS = (
    (("after-tool",), "moxi_cloud.ledger:on_tool", {"tools": [LEDGER_TOOL]}),
    (("ready", "turn"), "moxi_cloud.listener:ready"),
)

__all__ = ["LEDGER_TOOL", "LISTENERS"]
