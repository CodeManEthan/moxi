"""The daemon's health, the announcement's `HEALTH`: whether the control socket answers
`status` within `ASK_WAIT` seconds.

A socket that gives no status is not yet a door that isn't running: `silence` tells apart
nothing listening, no answer in time, an answer that is no status, and a socket that
can't be used, and `SILENCES` gives each its sentence and remedy, which the doctor's
process row shares.

The control socket is `moxi.ipc.address("connector", "control")`, newline JSON-RPC with
the core's `rpc.hello`. This reads it and nothing else: no network call.
"""

from __future__ import annotations

MODULE = "connector"
#: The control socket's endpoint name.
CONTROL = "control"
#: Seconds the daemon gets to answer.
ASK_WAIT = 2.0
#: The control socket's protocol versions this side speaks.
VERSIONS = (1, 1)
#: The fix printed by `moxi connector check` when the daemon doesn't answer, and by
#: `moxi connector code` and `moxi connector key` when they can't reach it to mint a grant:
#: `enable` starts a server that is down, and starts again one that runs but doesn't answer.
RESTART = "moxi connector enable"
#: What `enable` does with a server that runs but doesn't answer, and the fallback for a
#: server that answers but has to start again, which `enable` alone leaves as it is.
_ENABLE = ("run moxi connector enable, which gives a server that runs time to answer and "
           "then starts it again if it still doesn't answer. If the server answers but "
           "has to start again, run moxi connector disable, then moxi connector enable. "
           "Disabling revokes every grant")
RESTART_WORDS = ("restart the connector's server with moxi services restart connector/server "
                 "if services is installed. Restarting cuts the calls chat apps have in hand. "
                 "Without services, " + _ENABLE)
START_WORDS = ("start the connector's server with moxi services start connector/server "
               "if services is installed. Without services, run moxi connector enable, "
               "which starts a server that is down")
#: Each kind of silence of the control socket (`silence`): its sentence, its remedy's
#: words and the command they name, as `(problem, words, command)`.
SILENCES = {
    "cold": ("Nothing listens on the connector's control socket, so its door may have "
             "stopped",
             f"If the server has stopped, {START_WORDS}", None),
    "late": ("The connector's control socket gave no answer in time, so its door may be "
             "stuck or busy",
             "Check again in a moment. If it still gives no answer, " + RESTART_WORDS,
             ("moxi", "doctor", MODULE)),
    "odd": ("Something answered on the connector's control socket, but not with the "
            "door's status",
            "A door left running from an older version answers this way: "
            + RESTART_WORDS, None),
    "broken": ("Moxi could not use the connector's control socket, so whether its door "
               "serves is not known",
               "Check again in a moment. If it still fails, " + RESTART_WORDS,
               ("moxi", "doctor", MODULE)),
}


def ask(method: str, params: object = None, *, wait: float = ASK_WAIT) -> object:
    """Call `method` on the running daemon's control socket. Raises `moxi.ipc.IpcError`
    (`NotServing` when nothing listens) when it can't be asked."""
    from moxi import ipc

    with ipc.connect(ipc.address(MODULE, CONTROL), timeout_s=wait) as client:
        client.hello(VERSIONS)
        return client.call(method, params, timeout_s=wait)


def silence(exc: BaseException | None) -> str:
    """The kind of `SILENCES` for what `ask("status")` raised: `cold` when nothing listens,
    `late` when no answer came in time, `odd` for an answer that is no status (None: one
    that is not a mapping), and `broken` for anything else."""
    from moxi import ipc

    if isinstance(exc, ipc.NotServing):
        return "cold"
    if isinstance(exc, ipc.Timeout):
        return "late"
    if exc is None or isinstance(exc, (ipc.NotRpc, ipc.RpcError)):
        return "odd"
    return "broken"


def health():
    """The daemon's `HEALTH` row."""
    from moxi import ipc
    from moxi.doctor import Row

    try:
        answer = ask("status")
    except ipc.IpcError as exc:
        kind = silence(exc)
        problem, words, command = SILENCES[kind]
        if kind == "cold":
            return Row(MODULE, "server", "fail",
                       f"the control socket doesn't answer within {ASK_WAIT:g} s: {exc}",
                       RESTART, problem=problem, fix_words=words)
        return Row(MODULE, "server", "fail",
                   f"the control socket doesn't answer within {ASK_WAIT:g} s: {exc}",
                   problem=problem, fix_words=words,
                   fix_command=list(command) if command else None)
    url = answer.get("url") if isinstance(answer, dict) else None
    return Row(MODULE, "server", "ok",
               f"answers; the door's address is {url}" if url else
               "answers; the door has no public address yet")


__all__ = ["ASK_WAIT", "CONTROL", "MODULE", "RESTART", "RESTART_WORDS", "SILENCES",
           "START_WORDS", "VERSIONS", "ask", "health", "silence"]
