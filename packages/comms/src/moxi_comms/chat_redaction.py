"""secrets' chat redaction, as comms reaches it for text it puts in front of a chat in the
Claude apps: the `mail` line of the connector's startup tool, and a ring's frames and
reasons (`ring`).

secrets comes with comms' `connector` extra and comms needs it nowhere else, so it is
reached only at call time, through `moxi.modules.load("secrets")`; importing this module
imports nothing of secrets. When the chat sets can't run, `redaction` says why, and each
caller turns its part off or leaves the text out.
"""

from __future__ import annotations

from collections.abc import Callable

from moxi import modules

#: The secrets interface comms asks for.
SECRETS_INTERFACE = 1
#: What `chat_redact` returns for a text it couldn't scan.
UNSCANNED = "[REDACTED:unscanned]"


def redaction() -> tuple[Callable[[str], str] | None, str | None]:
    """secrets' `chat_redact` and None, or None and why it can't run: secrets missing or
    broken, no `chat_redact`, or a chat set that fails or can't scan an empty text."""
    found = modules.load("secrets", interface=SECRETS_INTERFACE)
    if not found.ok or found.api is None:
        return None, (f"the secrets module is {found.state}"
                      + (f" ({found.reason})" if found.reason else ""))
    chat_redact = getattr(found.api, "chat_redact", None)
    if not callable(chat_redact):
        return None, "the secrets module offers no chat_redact"
    try:
        empty = chat_redact("")
    except Exception as exc:  # noqa: BLE001 - any failure means no redaction
        return None, f"the chat sets can't run: {exc}"
    if empty != "":
        return None, "the chat sets came back unscanned on an empty text"
    return chat_redact, None


__all__ = ["SECRETS_INTERFACE", "UNSCANNED", "redaction"]
