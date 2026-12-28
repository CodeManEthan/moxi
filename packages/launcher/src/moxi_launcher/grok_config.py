"""Build the inline Grok config that keeps launch-time trust out of its commands.

Read the caller's JSON, then the user and managed TOML files, highest precedence
first. Keep all the caller's JSON settings and take only the first defined exclude
list. From disk only that list's names and patterns can enter the overlay. If
Grok would use a config-path overlay, the settings are uncertain, or a layer
names the trust variable in `set` or `env`, leave the caller's environment alone.
The recorded server experiments can also block the overlay.
Windows variable names in those tables are compared without regard to case.
All file reads are read-only.
"""

from __future__ import annotations

import json
import os
import stat
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from moxi import harnesses


GROK_CONFIG_ENV = "GROK_CONFIG"
GROK_CONFIG_PATH_ENV = "GROK_CONFIG_PATH"
GROK_TRUST_ENV = "GROK_FOLDER_TRUST"
SYSTEM_GROK_DIR = Path("/etc/grok")
POLICY = "shell_environment_policy"
KEPT = f"{GROK_TRUST_ENV} is kept from this session's commands."


class _Uncertain(Exception):
    """A reason safe to show without exposing a setting's value."""


@dataclass(frozen=True)
class Overlay:
    """The child-only value and the line the launch can show."""

    value: str | None = field(repr=False)
    line: str


def read(env: Mapping[str, str], *, is_windows: bool = os.name == "nt") -> Overlay:
    """Read the overlay for a Grok launch that sets its folder trust variable."""
    # The composer owns the launch limits and also consumes this read's answer.
    from .compose.common import TooLong, check_sizes

    if is_windows:
        env = {name.upper(): value for name, value in env.items()}
    try:
        value = _merge(env, is_windows=is_windows)
        check_sizes((), values={}, env={GROK_CONFIG_ENV: value}, is_windows=is_windows)
    except _Uncertain as exc:
        reason = str(exc)
    except TooLong:
        reason = f"the merged {GROK_CONFIG_ENV} would exceed the launcher's size limit"
    else:
        return Overlay(value, KEPT)
    return Overlay(None, f"A Grok started from inside this session will trust its folder: "
                         f"{reason}.")


def _reject_json_constant(_token: str) -> None:
    raise ValueError("Nonfinite number in JSON")


def _file(path: Path, layer: str) -> dict:
    is_json = path.suffix == ".json"
    syntax = "JSON" if is_json else "TOML"
    unreadable = f"{layer} can't be read as {syntax}"
    try:
        try:
            mode = path.stat().st_mode
        except FileNotFoundError:
            if path.is_symlink():
                raise _Uncertain(unreadable) from None
            return {}
        if not stat.S_ISREG(mode):
            raise _Uncertain(unreadable)
        text = path.read_text(encoding="utf-8")
        if is_json:
            data = json.loads(text, parse_constant=_reject_json_constant)
            if not isinstance(data, dict):
                raise _Uncertain(unreadable)
            return data
        return tomllib.loads(text)
    except (OSError, ValueError, RecursionError):
        raise _Uncertain(unreadable) from None


def _table(data: dict, name: str, layer: str, *, prefix: str = "") -> dict:
    table = data.get(name, {})
    if not isinstance(table, dict):
        raise _Uncertain(f"{layer} has a {prefix}{name} that isn't a table")
    return table


def _check_patches(data: dict, layer: str) -> None:
    for key in ("campaigns", "experiments", "version_overrides"):
        entries = data.get(key, [])
        if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
            raise _Uncertain(f"{layer} has unreadable {key} entries")
        for entry in entries:
            patches = [entry]
            if key == "experiments":
                arms = _table(entry, "arms", layer, prefix="experiments.")
                if not all(isinstance(arm, dict) for arm in arms.values()):
                    raise _Uncertain(f"{layer} has unreadable experiments arms")
                patches.extend(arms.values())
            for patch in patches:
                for name in (POLICY, "env"):
                    if name in patch:
                        raise _Uncertain(f"{layer} has a {key} entry naming {name}")


def _exclude(data: dict, layer: str, *, is_windows: bool) -> list[str] | None:
    _check_patches(data, layer)
    policy = _table(data, POLICY, layer)
    for name, table in ((f"{POLICY}.set", _table(policy, "set", layer, prefix=f"{POLICY}.")),
                        ("env", _table(data, "env", layer))):
        if any((key.upper() if is_windows else key) == GROK_TRUST_ENV for key in table):
            raise _Uncertain(f"{layer} names {GROK_TRUST_ENV} in {name}")
    if "exclude" not in policy:
        return None
    exclude = policy["exclude"]
    if not isinstance(exclude, list) or not all(isinstance(name, str) for name in exclude):
        raise _Uncertain(f"{layer} has a {POLICY}.exclude that isn't a list of strings")
    return exclude


def _merge(env: Mapping[str, str], *, is_windows: bool) -> str:
    own = env.get(GROK_CONFIG_ENV)
    if not own and env.get(GROK_CONFIG_PATH_ENV):
        raise _Uncertain(f"{GROK_CONFIG_PATH_ENV} is set without {GROK_CONFIG_ENV}")
    try:
        data = json.loads(own) if own else {}
    except (ValueError, RecursionError):
        raise _Uncertain(f"{GROK_CONFIG_ENV} can't be read as JSON") from None
    if not isinstance(data, dict):
        raise _Uncertain(f"{GROK_CONFIG_ENV} isn't a JSON object")
    exclude = _exclude(data, GROK_CONFIG_ENV, is_windows=is_windows)

    try:
        grok_dir = harnesses.own_dir("grok", env)
    except (LookupError, OSError, ValueError):
        grok_dir = None
    if grok_dir is None or not grok_dir.is_absolute():
        raise _Uncertain("Grok's home folder could not be located")
    managed = [(grok_dir / "managed_config.toml", "Grok home's managed_config.toml")]
    requirements = [(grok_dir / "requirements.toml", "Grok home's requirements.toml")]
    if not is_windows:
        managed.append((SYSTEM_GROK_DIR / "managed_config.toml", "system managed_config.toml"))
        requirements.append((SYSTEM_GROK_DIR / "requirements.toml", "system requirements.toml"))
    for path, layer in [(grok_dir / "config.toml", "Grok home's config.toml"), *managed]:
        names = _exclude(_file(path, layer), layer, is_windows=is_windows)
        if exclude is None:
            exclude = names
    for path, layer in requirements:
        pins = _file(path, layer)
        if POLICY in pins:
            raise _Uncertain(f"{layer} names {POLICY}")
        _check_patches(pins, layer)

    remote_path = grok_dir / "experiments_remote.json"
    remote_layer = f"Grok home's {remote_path.name}"
    experiments = _file(remote_path, remote_layer).get("experiments")
    if experiments is not None:
        _check_patches({"experiments": experiments}, remote_layer)

    names = list(exclude) if exclude is not None else []
    managed_names = (GROK_TRUST_ENV,) if own else (GROK_TRUST_ENV, GROK_CONFIG_ENV)
    for name in managed_names:
        if name in names:
            first = names.index(name) + 1
            names[first:] = [entry for entry in names[first:] if entry != name]
        else:
            names.append(name)
    data.setdefault(POLICY, {})["exclude"] = names
    try:
        value = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        value.encode("utf-8")  # Grok's JSON reader requires valid Unicode.
    except (ValueError, RecursionError):
        raise _Uncertain(f"{GROK_CONFIG_ENV} can't be written as Grok JSON") from None
    return value
