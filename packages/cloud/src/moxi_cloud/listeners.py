"""cloud's registration with turns for session events (the
`moxi.turns.listeners` group). Standard library only."""

LISTENERS = (
    (("ready", "turn"), "moxi_cloud.listener:ready"),
)

__all__ = ["LISTENERS"]
