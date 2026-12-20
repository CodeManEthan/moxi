"""Refuse a Claude apiKeyHelper launch when its environment would override the key."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping

from . import catalog
from .compose import Composition
from .compose import common

HELPER_KEY = "apiKeyHelper"
_CREDENTIALS = ("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY")


def _settings(composition: Composition) -> Mapping[str, object]:
    if composition.settings_file is not None:
        content = json.loads(composition.settings_file.text)
        return content if isinstance(content, dict) else {}
    given = catalog.read_settings(composition.harness, composition.values,
                                  cwd=common.cwd_of(composition.values))
    if given is None:
        return {}
    return common.settings_content(given)


def names_key_helper(composition: Composition) -> bool:
    """Whether this Claude composition names a non-empty ``apiKeyHelper``."""
    return (composition.harness == "claude"
            and bool(_settings(composition).get(HELPER_KEY)))


def _named(env: Mapping[str, str], wanted: str, *,
           is_windows: bool) -> tuple[str, str] | None:
    norm = str.upper if is_windows else (lambda name: name)
    return next(((name, value) for name, value in env.items() if norm(name) == wanted), None)


def _overriding(env: Mapping[str, str], *, is_windows: bool) -> str | None:
    for wanted in common.PROVIDER_SWITCHES:
        found = _named(env, wanted, is_windows=is_windows)
        if found is not None and common.no_credentials({wanted: found[1]}, ()):
            return found[0]
    for wanted in _CREDENTIALS:
        found = _named(env, wanted, is_windows=is_windows)
        if found is not None:
            return found[0]
    return None


def refusal(composition: Composition, env: Mapping[str, str], *,
            is_windows: bool = os.name == "nt") -> catalog.Refused | None:
    """A refusal when ``env`` names a credential above the composition's helper. Windows
    reads names without case, so there they are matched so too."""
    if not names_key_helper(composition):
        return None
    name = _overriding(env, is_windows=is_windows)
    if name is None:
        return None
    return catalog.Refused(
        "settings",
        f"{name} is set in this launch's environment and takes precedence over its "
        "apiKeyHelper, so Claude could bill that credential instead",
        f"unset {name} for this launch, or drop apiKeyHelper from its settings",
    )
