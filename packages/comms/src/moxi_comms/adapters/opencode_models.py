"""The launch model of an OpenCode roster row: a free model, chosen from a model list
OpenCode refreshed for this launch.

Before the host starts, the wrapper has OpenCode refresh its model list (`refresh`,
`opencode models --refresh`) within `MODELS_REFRESH_TIMEOUT`, so a model retired since
OpenCode last fetched the list is not offered. A refresh that fails or overruns leaves
the list as it stands, and the launch says so with the list's age (`MODELS_STALE`).

Then it reads what OpenCode offers (`offered_free`, `opencode models --verbose --pure`),
which prints each model as a `provider/model` line followed by its JSON. A model is free
when every price in its `cost` is zero (`free_models`). That listing is sorted by id; the
free models keep the order of OpenCode's own model list file (`models_list_file`), as
OpenCode's server lists them, and the listing's own order only where that file can't be
read. `choose_default` then picks the launch's model from the row's list.

Both commands run in the row's directory under the environment the host will run with,
`OPENCODE_CONFIG_CONTENT` included, so they read the config the session will.

**OpenCode 2** has neither `--pure` nor `--verbose`, and a plain `opencode models` starts
its background service, which stays. It gives a model's price only on a running server:
`GET /api/model` lists each model with its `cost` (input, output and cache prices per
million tokens), and that list was empty right after a server's start. Nothing comms may
run before the launch prints a price, and comms never takes a model whose price it
doesn't know for free. So on 2.x a roster launch that asks for a free model runs neither
command and is refused in words that say what to do (`no_price_words`).
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import time
from pathlib import Path

from . import opencode_roster

log = logging.getLogger("comms.opencode.models")

#: The launch notices: the zero-retention default isn't offered.
NO_FREE_MODEL = ("no free model offered: OpenCode will use its own default, which may be "
                 "a paid model if your own credentials allow one")
FALLBACK_MODEL = ("{wanted} is not offered: this session's default is {model}, another "
                  "free model, which is not the zero-retention one and may keep or train "
                  "on what the session sends it")
#: The launch notice when a later entry of the shipped default list is chosen.
SHIPPED_DEFAULT = ("{wanted} is not offered: this session's default is {model}, one of "
                   "comms' shipped zero-retention defaults")
#: The launch notice when OpenCode's model list could not be refreshed. `age` is
#: "last written <age> ago", or "of unknown age".
MODELS_STALE = ("OpenCode's model list could not be refreshed ({reason}); this launch "
                "chose from the list as it stands, {age}")

#: The refresh a launch runs before its host starts: OpenCode fetches its model list
#: and writes it at once. Measured on OpenCode 1.18.34: 1.2 to 1.5 s, one download of
#: about 6 MB. It exits 0 and says "Models cache refreshed" when the fetch failed too;
#: only the error line it logs tells (`MODELS_FETCH_FAILED`).
MODELS_REFRESH_ARGS = ("models", "--refresh", "--pure", "--print-logs", "--log-level",
                       "ERROR", "opencode")
MODELS_REFRESH_TIMEOUT = 20.0
MODELS_FETCH_FAILED = "Failed to fetch models.dev"
#: The listing of every offered model with its details.
MODELS_LIST_ARGS = ("models", "--verbose", "--pure")

#: Where an automatic fallback comes from: OpenCode Zen, whose free models need no
#: account. A model of any other provider is a fallback only when the roster names it.
ZEN = "opencode/"


#: Why a roster launch that asks for a free model is refused on OpenCode 2, and the way on.
NO_PRICE_2 = ("OpenCode {version} gives a model's price only on its running server, not "
              "before the launch, so comms can't tell which of the row's models is free, "
              "and it never takes a model whose price it doesn't know. Launch it by name "
              "with the model you choose (moxi comms opencode --name NAME --model "
              "provider/model), or install OpenCode 1 for the roster's free choice: "
              "{install}")


def no_price_words(version: str | None) -> str:
    """`NO_PRICE_2` for the OpenCode `version` the host would run."""
    import moxi_turns

    return NO_PRICE_2.format(version=version or "2", install=moxi_turns.opencode.INSTALL_1X)


class ModelsUnread(OSError):
    """OpenCode's model listing could not be read: the launch ends with this reason."""


def free_models(providers: dict | None) -> list:
    """The models a `GET /config/providers` answer offers at no cost, as
    `provider/model`, in the answer's order. A model is free when every price in its
    `cost` is zero."""
    found = []
    for provider in (providers or {}).get("providers") or []:
        for model_id, model in (provider.get("models") or {}).items():
            cost = model.get("cost") if isinstance(model, dict) else None
            if not isinstance(cost, dict):
                continue
            prices = [cost.get("input"), cost.get("output")]
            cache = cost.get("cache") or {}
            prices += [cache.get("read", 0), cache.get("write", 0)]
            if all(isinstance(p, (int, float)) and p == 0 for p in prices):
                found.append(f"{provider.get('id')}/{model_id}")
    return found


def choose_default(wanted: list, offered_free: list) -> tuple:
    """(the launch default or None, the notice to show or None).

    The roster's first model when it is offered free; else the roster's next named
    model that is; else the first free Zen model offered; else none at all. Only free
    models are ever chosen. A model other than the first is said: as one of the
    shipped zero-retention defaults when it is one, else as not the zero-retention
    one."""
    if wanted and wanted[0] in offered_free:
        return wanted[0], None
    first = wanted[0] if wanted else opencode_roster.DEFAULT_MODEL
    for model in list(wanted[1:]) + [m for m in offered_free if m.startswith(ZEN)]:
        if model in offered_free:
            said = (SHIPPED_DEFAULT if model in opencode_roster.DEFAULT_MODELS
                    else FALLBACK_MODEL)
            return model, said.format(wanted=first, model=model)
    return None, NO_FREE_MODEL


def models_list_file(env) -> Path | None:
    """The model list OpenCode 1.18.34 reads, `$XDG_CACHE_HOME/opencode/models.json`
    (`~/.cache` by default), or None when `OPENCODE_MODELS_URL` or
    `OPENCODE_MODELS_PATH` points it at another one."""
    if env.get("OPENCODE_MODELS_URL") or env.get("OPENCODE_MODELS_PATH"):
        return None
    cache = env.get("XDG_CACHE_HOME") or os.path.join(
        env.get("HOME") or os.path.expanduser("~"), ".cache")
    return Path(cache) / "opencode" / "models.json"


def age_words(seconds: float) -> str:
    """An age in one unit, rounded down: "40 s", "12 min", "5 h", "3 d"."""
    seconds = max(0, int(seconds))
    if seconds < 90:
        return f"{seconds} s"
    if seconds < 90 * 60:
        return f"{seconds // 60} min"
    if seconds < 48 * 3600:
        return f"{seconds // 3600} h"
    return f"{seconds // 86400} d"


def list_age(env, now=None) -> str:
    """How old the model list is, for `MODELS_STALE`: "last written <age> ago", or "of
    unknown age" when the file is missing or OpenCode is pointed at another one."""
    path = models_list_file(env)
    try:
        written = path.stat().st_mtime if path is not None else None
    except OSError:
        written = None
    if written is None:
        return "of unknown age"
    return f"last written {age_words((time.time() if now is None else now) - written)} ago"


def refresh(binary: str, env: dict, cwd: str) -> str | None:
    """Have OpenCode refresh its model list, under `env` in `cwd` and within
    `MODELS_REFRESH_TIMEOUT`. None when it did; else the `MODELS_STALE` notice, with why
    and the age of the list the launch then chooses from.

    It refreshed when the command exits 0 in time with no `MODELS_FETCH_FAILED` line on
    stderr. It runs through the core's `moxi.proc.run`, so an overrun is killed whole,
    with everything it started, on every system."""
    from moxi import proc as moxi_proc

    reason = None
    try:
        done = moxi_proc.run([binary, *MODELS_REFRESH_ARGS], timeout_s=MODELS_REFRESH_TIMEOUT,
                             env=env, cwd=cwd, first_signal="SIGKILL")
    except subprocess.TimeoutExpired:
        reason = f"no answer within {MODELS_REFRESH_TIMEOUT:g}s"
    except OSError as exc:
        reason = f"opencode did not run: {exc}"
    else:
        err = (done.stderr or b"").decode(errors="replace")
        if done.returncode != 0:
            reason = f"exit {done.returncode}"
        elif MODELS_FETCH_FAILED in err:
            reason = MODELS_FETCH_FAILED
    if reason is None:
        log.info("OpenCode's model list refreshed")
        return None
    return MODELS_STALE.format(reason=reason, age=list_age(env))


def parse_listing(text: str) -> list:
    """`[(provider/model, its JSON object)]` from `opencode models --verbose`'s output,
    in its order: each model is a `provider/model` line, then its JSON. A line that is
    neither is skipped."""
    decoder = json.JSONDecoder()
    found, position, size = [], 0, len(text)
    while position < size:
        end = text.find("\n", position)
        end = size if end < 0 else end
        line = text[position:end].strip()
        position = end + 1
        if not line or "/" not in line or line[0] in "{[":
            continue
        rest = len(text[position:]) - len(text[position:].lstrip())
        try:
            value, used = decoder.raw_decode(text, position + rest)
        except ValueError:
            continue
        if isinstance(value, dict):
            found.append((line, value))
        position = used
    return found


def file_order(env) -> list | None:
    """Every `provider/model` of OpenCode's model list file, in the file's order, or None
    when the file is pointed elsewhere, missing or doesn't parse."""
    path = models_list_file(env)
    if path is None:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    order = []
    for provider_id, provider in data.items():
        models = provider.get("models") if isinstance(provider, dict) else None
        if isinstance(models, dict):
            order += [f"{provider_id}/{model_id}" for model_id in models]
    return order


def providers_answer(listing: list, order: list | None) -> dict:
    """The listing as a `GET /config/providers` answer: models in `order` first, in its
    order, then those it doesn't name, in the listing's."""
    rank = {model: n for n, model in enumerate(order or [])}
    ranked = sorted(enumerate(listing),
                    key=lambda item: (rank.get(item[1][0], len(rank)), item[0]))
    providers: dict = {}
    for _, (full, model) in ranked:
        provider, _, model_id = full.partition("/")
        providers.setdefault(provider, {"id": provider, "models": {}})["models"][model_id] \
            = model
    return {"providers": list(providers.values())}


def offered_free(binary: str, env: dict, cwd: str) -> list:
    """The free models OpenCode offers under `env` in `cwd`, in its model list file's
    order (`providers_answer`). Raises `ModelsUnread` when the listing fails, overruns
    `MODELS_REFRESH_TIMEOUT` or prints no model."""
    from moxi import proc as moxi_proc

    try:
        done = moxi_proc.run([binary, *MODELS_LIST_ARGS], timeout_s=MODELS_REFRESH_TIMEOUT,
                             env=env, cwd=cwd, first_signal="SIGKILL")
    except subprocess.TimeoutExpired:
        raise ModelsUnread(f"the model listing gave no answer within "
                           f"{MODELS_REFRESH_TIMEOUT:g}s") from None
    except OSError as exc:
        raise ModelsUnread(f"the model listing did not run: {exc}") from None
    if done.returncode != 0:
        raise ModelsUnread(f"the model listing exited {done.returncode}")
    listing = parse_listing((done.stdout or b"").decode(errors="replace"))
    if not listing:
        raise ModelsUnread("the model listing named no model")
    order = file_order(env)
    if order is None:
        log.info("OpenCode's model list file can't be read; the free models keep the "
                 "listing's order")
    return free_models(providers_answer(listing, order))


def choose(wanted: list, binary: str, env: dict, cwd: str) -> tuple:
    """(the launch's model or None, its notices): the refresh, the listing, then
    `choose_default` over the row's `wanted` models. Raises `ModelsUnread`."""
    notices = []
    stale = refresh(binary, env, cwd)
    if stale:
        notices.append(stale)
    model, notice = choose_default(list(wanted), offered_free(binary, env, cwd))
    if notice:
        notices.append(notice)
    return model, notices


__all__ = [
    "FALLBACK_MODEL",
    "MODELS_FETCH_FAILED",
    "MODELS_LIST_ARGS",
    "MODELS_REFRESH_ARGS",
    "MODELS_REFRESH_TIMEOUT",
    "MODELS_STALE",
    "ModelsUnread",
    "NO_FREE_MODEL",
    "NO_PRICE_2",
    "SHIPPED_DEFAULT",
    "ZEN",
    "age_words",
    "choose",
    "choose_default",
    "file_order",
    "free_models",
    "list_age",
    "models_list_file",
    "no_price_words",
    "offered_free",
    "parse_listing",
    "providers_answer",
    "refresh",
]
