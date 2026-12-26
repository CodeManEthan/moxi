"""Compare the saved inputs and resolved values of a launch shown on Home."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping

from . import catalog, presets
from .compose.common import Composition


class Changed(catalog.Refused):
    """The launch now resolves differently from the answer the box showed."""

    code = "resolution-changed"

    def __init__(self):
        super().__init__(None, "What will run has changed", "review the box and press again")


def _digest(values: Mapping[str, object]) -> str:
    def plain(value):
        if isinstance(value, Mapping):
            return dict(value)
        return str(value)

    return hashlib.sha256(json.dumps(values, sort_keys=True, default=plain,
                                     separators=(",", ":")).encode()).hexdigest()


def form(found: presets.Presets, preset: presets.Preset | None) -> str:
    """The saved launch inputs a preset form was drawn from."""
    return _digest({
        "defaults": found.defaults,
        "preset": None if preset is None else preset.values,
        "children": found.children,
        "default_children": found.default_children,
        "preset_children": None if preset is None else preset.children,
    })


def version(resolved: presets.Resolved, composition: Composition) -> str:
    """The launch's resolved choices, before it receives generated ids and a session name."""
    values = resolved.values_json()
    # Consent permits the resolution. It is checked separately on each launch.
    values.pop("off_posture", None)
    return _digest({
        "values": values,
        "target": composition.target,
        "mode": composition.mode,
        "identity": resolved.identity,
        "scope": resolved.scope,
        "project": resolved.project_key,
        "cwd": composition.values.get("cwd") if not resolved.scratch else None,
        "links": sorted(resolved.links),
        "settings": resolved.settings.content if resolved.settings is not None else None,
        "brief": composition.brief,
        "not_applied": composition.not_applied,
    })
