"""The launcher's optional client for usage accounts and passive job observations."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from moxi import files, modules
from moxi.paths import Layout

USAGE_INTERFACE = 12
#: The usage interface whose `begin_job` takes a run's label, `group` and `part`.
LABEL_INTERFACE = 23
STORE_FILE = "usage-store.json"


class UsageMissing(LookupError):
    """usage is absent or lacks the account and job contract."""


@dataclass(frozen=True, slots=True)
class Selected:
    """The account facts one queue run needs."""

    id: str
    harness: str
    variable: str | None
    value: str | None
    source_root: str
    stamp: str


def api() -> Any | None:
    """usage's launcher-facing API, or None when it is unavailable."""
    found = modules.load("usage", interface=USAGE_INTERFACE)
    if found.state != modules.PRESENT or found.api is None:
        return None
    return found.api


def select(harness: str, usage_account: str | None, *, api: Any = ...,
           env: Mapping[str, str] | None = None) -> Selected | None:
    """Select an entry's account. None preserves an accountless launch without usage."""
    if usage_account is None:
        return None
    if api is ...:
        api = globals()["api"]()
    call = getattr(api, "account_home", None) if api is not None else None
    if call is None:
        raise UsageMissing("usage is not installed or offers no account interface")
    found = call(harness, usage_account, env=env)
    get = (found.get if isinstance(found, Mapping)
           else (lambda name, default=None: getattr(found, name, default)))
    ident = str(get("usage_account_id") or "")
    if not ident:
        raise ValueError("usage returned an account with no id")
    return Selected(ident, str(get("harness") or harness),
                    str(get("variable")) if get("variable") else None,
                    str(get("value")) if get("value") else None,
                    str(get("source_root") or ""), str(api.ACCOUNT_ENV))


def account_checker(api: Any = ..., *,
                    env: Mapping[str, str] | None = None):
    """A rotation checker for usage-account selection."""
    if api is ...:
        api = globals()["api"]()

    def check(harness: str, usage_account: str | None) -> list[str]:
        try:
            select(harness, usage_account, api=api, env=env)
        except UsageMissing:
            if usage_account is None:
                return []
            raise
        except (LookupError, ValueError) as exc:
            return [str(exc)]
        return []

    return check


def observe(harness: str, *, api: Any = ..., env: Mapping[str, str] | None = None,
            launch_env: Mapping[str, str] | None = None) -> Selected | None:
    """The account usage observes a launch of ``harness`` under, by the sessions root of
    ``launch_env`` (None: ``env``, the queue's), with no home variable: it never changes
    the launch. usage's stamp is taken out of ``launch_env`` first, as the composer takes
    it out of the child. None without usage's `observed_account`, for a harness usage
    names no session reader of, and when the root is no one account's. Passes on what
    usage raises."""
    if api is ...:
        api = globals()["api"]()
    call = getattr(api, "observed_account", None) if api is not None else None
    if call is None:
        return None
    readers = getattr(api, "session_readers", None)
    if readers is not None and harness not in readers():
        return None
    stamp = str(api.ACCOUNT_ENV)
    if launch_env is not None:
        launch_env = {name: value for name, value in launch_env.items() if name != stamp}
    found = call(harness, env=env, launch_env=launch_env)
    if found is None:
        return None
    get = (found.get if isinstance(found, Mapping)
           else (lambda name, default=None: getattr(found, name, default)))
    ident = str(get("usage_account_id") or "")
    if not ident:
        raise ValueError("usage returned an observed account with no id")
    return Selected(ident, harness, None, None, str(get("source_root") or ""), stamp)


def limit_rows(harness: str, usage_account: str | None, *, api: Any = ...,
               env: Mapping[str, str] | None = None) -> tuple[Any, ...]:
    """usage's limit rows for a run's recorded account, read once with its pull on.

    An `unlisted` run names no account to usage, which then answers for the harness's
    one account. When the core accounts list has rows of the harness, usage can't tell
    which of them that run used, so it is not asked and LookupError says so. Raises
    UsageMissing without usage's interface, and passes on what usage raises.
    """
    from . import accounts

    if usage_account == accounts.UNLISTED:
        if accounts.configured(harness, env):
            raise LookupError(f"the run's account is {accounts.UNLISTED}, and the "
                              f"accounts list has {harness} accounts")
        usage_account = None
    if api is ...:
        api = globals()["api"]()
    call = getattr(api, "limits", None) if api is not None else None
    if call is None:
        raise UsageMissing("usage is not installed or offers no limits interface")
    return tuple(call(harness=harness, usage_account=usage_account, pull=True,
                      env=env).rows)


def launch_env(selected: Selected | None, env: Mapping[str, str] | None = None
               ) -> dict[str, str] | None:
    """The queue process environment with only the selected harness-home change."""
    if selected is None:
        return None if env is None else dict(env)
    child = dict(os.environ if env is None else env)
    if selected.variable is not None:
        if selected.value is None:
            child.pop(selected.variable, None)
        else:
            child[selected.variable] = selected.value
    return child


def offers_labels(api: Any) -> bool:
    """Whether `api` is usage's API as installed and offers `LABEL_INTERFACE`: an older
    usage, or none, is given no label."""
    if api is None:
        return False
    found = modules.load("usage", interface=LABEL_INTERFACE)
    return found.ok and found.api is api


def begin(api: Any, run_id: str, entry: str, selected: Selected, work: str,
          model: str | None, started_at: float, *, label: tuple[str, str] | None = None,
          env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Begin a usage observation and return its JSON-safe handle. `label`, the run's
    group and part, goes with it where usage offers labels (`offers_labels`); an older
    usage begins the observation as before, with none."""
    if label is not None and offers_labels(api):
        group, part = label
        start = api.begin_job(run_id, entry, selected.harness, selected.id, work, model,
                              started_at, group=group, part=part, env=env)
    else:
        start = api.begin_job(run_id, entry, selected.harness, selected.id, work, model,
                              started_at, env=env)
    return dict(start.as_dict())


def finish(api: Any, handle: Mapping[str, Any], ended_at: float, outcome: str,
           session_id: str | None, *, env: Mapping[str, str] | None = None
           ) -> dict[str, Any]:
    """Finish a usage observation from the handle persisted on a queue run."""
    start = api.JobStart(**dict(handle))
    result = api.finish_job(start, ended_at, outcome, session_id, env=env)
    return dict(result.as_dict())


def record_path(env: Mapping[str, str] | None = None) -> Path:
    return Layout("launcher").state_dir(env) / STORE_FILE


def record_state_home(api: Any, *, env: Mapping[str, str] | None = None) -> str | None:
    """Record the usage state home this launcher process sees."""
    call = getattr(api, "state_home", None) if api is not None else None
    if call is None:
        return None
    home = str(call(env=env))
    files.atomic_write(record_path(env), json.dumps({"state_home": home}, sort_keys=True))
    return home


def recorded_state_home(env: Mapping[str, str] | None = None) -> str | None:
    """The last usage state home a queue tick recorded, or None."""
    try:
        found = json.loads(record_path(env).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    value = found.get("state_home") if isinstance(found, dict) else None
    return str(value) if value else None


__all__ = ["LABEL_INTERFACE", "STORE_FILE", "USAGE_INTERFACE", "Selected", "UsageMissing",
           "account_checker", "api", "begin", "finish", "launch_env", "limit_rows",
           "observe", "offers_labels", "record_path", "record_state_home",
           "recorded_state_home", "select"]
