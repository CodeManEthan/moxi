"""Per-launch context a fork inherits from the launcher."""

#: The session id a launch forked, stamped by the launcher for the new session only.
FORK_OF_ENV = "MOXI_TURNS_FORK_OF"


__all__ = ["FORK_OF_ENV"]
