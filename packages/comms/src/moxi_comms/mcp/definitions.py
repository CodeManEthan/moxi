"""What a session's model reads of comms' six tools: their names, descriptions and input
schemas.

The daemon's endpoint serves these (`mcp.tools`), and comms' start preview counts them
(`moxi_comms.start_preview`). This module imports neither the MCP library nor the daemon,
so a reader that only wants the definitions loads neither. The output schemas, which no
tool sends to the model, stay with the tools.

`definitions(expiry, taught=...)` gives each tool's name, description and input schema,
in the order `tools/list` gives them, as the endpoint lists them. `send` and `reply`
publish `steer`; their functions also take `interrupt`, its older spelling, which no
schema names (`mcp.tools`).
"""

from __future__ import annotations

from .. import asks, config, words

#: The six tools, in the order `tools/list` gives them.
NAMES_OF_TOOLS = ("send", "reply", "agents", "whoami", "history", "remove")

#: `history`'s bounds on `limit`, and its default.
HISTORY_LIMIT = (1, 200)
HISTORY_DEFAULT = 20

POSTURES = ("none", "optional", "once", "open")


# --------------------------------------------------------------------------- the texts

def descriptions(expiry: str = "24h", *, taught: bool = False) -> dict[str, str]:
    """Each tool's description, as the agent reads it. `expiry` is the config's
    `[delivery] expiry`, the expiry of a send that sets none. `taught` adds the line
    that teaches `ask` and `asks` (`asks.TAUGHT_TOOL`) to `send` and `reply`, as the
    daemon does while a module answers `moxi.comms.asks`."""
    teach = f" {asks.TAUGHT_TOOL}" if taught else ""
    relay = (" words: only what the operator said, each quote exactly as heard, none of "
             "your reading; asked: the question as put to the operator. Leave both out "
             "with nothing to relay; asked needs words.")
    spoken = _spoken(expiry)
    expires = (f"An undelivered message expires after {spoken} unless you set expires; "
               "nobody is told when one expires." if spoken else
               "An undelivered message waits until it is delivered unless you set "
               "expires; nobody is told when one expires.")
    return {
        "send": (
            "Send a message to agents or the operator by name. posture says what you "
            "want back: none (no reply), optional, once (one answer), or open (a "
            "back-and-forth). It waits in each recipient's inbox until they are idle. "
            "Set steer to reach a busy recipient between its tool calls where its "
            "setup and harness allow; a NOTE says when not. "
                f"{expires} Set new when a recipient owes you a "  # noqa: MX7 -- expires is a sentence
            "reply and this is something else. Set new_name to message a name that "
            f"hasn't started yet.{relay}{teach}"),
        "reply": (
            "Reply to a message by its id. The reply goes to whoever sent it, or for "
            "your own message to its recipients. A reply to a once message asks nothing "
            "back unless you set a posture; in an open exchange it stays open. expires, "
            f"steer, ask, asks, see and on work as in send.{relay}{teach}"),
        "agents": (
            "List the agents you can message: each name, whether its session is running "
            "now, and its harness."),
        "whoami": (
            "Show the identity this session holds: the name others use to message you. "
            "An identity is a name only one session can hold at a time."),
        "history": (
            "Read recent messages to and from an identity, newest last, with who really "
            "sent each. Expired and withdrawn messages say so. To read further back, skip "
            "that many of the newest messages."),
        "remove": (
            "Withdraw a message you sent from every recipient who hasn't had it yet; the "
            "result says who had it."),
    }


def _spoken(expiry: str) -> str | None:
    """`24h` as `24 hours`, in the unit it is written in; None for `never`."""
    try:
        seconds = config.parse_duration(expiry)
    except ValueError:
        return "24 hours"
    if seconds is None:
        return None
    raw = str(expiry).strip().lower()
    n = int(raw[:-1])
    unit = {"s": "second", "m": "minute", "h": "hour", "d": "day"}[raw[-1]]
    return f"{n} {unit}" + ("" if n == 1 else "s")


# --------------------------------------------------------------------------- the schemas

_STR = {"type": "string"}
_BOOL = {"type": "boolean", "default": False}
_ID = {"type": "string", "description": "a message id"}
_EXPIRES = {"type": "string", "description": "30m, 6h, 3d or never"}
_STRS = {"type": "array", "items": _STR}
_NULL_STR = {"type": ["string", "null"]}
#: The questions a send or reply puts to the user.
_ASK = {"type": "array", "items": _STR,
        "description": "new questions for the user, one sentence each"}
_ASKS = {"type": "array", "items": _STR,
         "description": "recorded questions: <round>:Q<n> or <project>:P<n>"}
_ON = {"type": "string", "description": "where questions go: a round or project"}
_SEE = {"type": "array", "items": _STR,
        "description": "references for the questions in ask: pointers such as "
                       "file:design.md#<anchor>, comms:<id> or <session>@<UTC time>"}
#: The operator's own words a send or reply relays, and the question they answered.
_WORDS = {"type": "array", "items": _STR, "minItems": 1, "maxItems": words.SAID_MAX,
          "description": "the operator's quotes, exactly as heard"}
_ASKED = {"type": "string", "description": "the question put to the operator"}

#: Each tool's `inputSchema`.
INPUTS: dict[str, dict] = {
    "send": {"type": "object", "properties": {
        "to": {"type": "array", "items": _STR, "minItems": 1,
               "description": "names to send to"},
        "text": _STR,
        "posture": {"type": "string", "enum": list(POSTURES)},
        "expires": _EXPIRES,
        "steer": _BOOL,
        "reply_to": _ID,
        "new": _BOOL,
        "new_name": _BOOL,
        "ask": _ASK,
        "asks": _ASKS,
        "see": _SEE,
        "on": _ON,
        "words": _WORDS,
        "asked": _ASKED,
    }, "required": ["to", "text", "posture"]},
    "reply": {"type": "object", "properties": {
        "message_id": _ID,
        "text": _STR,
        "posture": {"type": "string", "enum": list(POSTURES),
                    "description": "unset: a reply to a once message asks nothing back; "
                                   "in an open exchange it stays open"},
        "expires": _EXPIRES,
        "steer": _BOOL,
        "ask": _STRS,
        "asks": _STRS,
        "see": _STRS,
        "on": _STR,
        "words": _WORDS,
        "asked": _ASKED,
    }, "required": ["message_id", "text"]},
    "agents": {"type": "object", "properties": {}},
    "whoami": {"type": "object", "properties": {}},
    "history": {"type": "object", "properties": {
        "identity": {"type": "string", "description": "default: yours"},
        "limit": {"type": "integer", "minimum": HISTORY_LIMIT[0],
                  "maximum": HISTORY_LIMIT[1], "default": HISTORY_DEFAULT},
        "skip": {"type": "integer", "minimum": 0, "default": 0},
    }},
    "remove": {"type": "object", "properties": {"message_id": _ID},
               "required": ["message_id"]},
}


def definitions(expiry: str = "24h", *, taught: bool = False) -> list[dict]:
    """Each tool as the endpoint lists it to the model, in `NAMES_OF_TOOLS` order: its
    `name`, its `description` (`descriptions(expiry, taught=taught)`) and its
    `inputSchema` (`INPUTS`)."""
    texts = descriptions(expiry, taught=taught)
    return [{"name": name, "description": texts[name], "inputSchema": INPUTS[name]}
            for name in NAMES_OF_TOOLS]


__all__ = ["HISTORY_DEFAULT", "HISTORY_LIMIT", "INPUTS", "NAMES_OF_TOOLS", "POSTURES",
           "definitions", "descriptions"]
