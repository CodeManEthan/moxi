"""Explicit, non-destructive migration of legacy flat chat handoffs."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from moxi import modules

from .. import frontmatter as _fm
from . import chathandoffs, handoff, pathrules


@dataclass
class Migration:
    source: str
    destination: str
    state: str = "planned"
    error: str | None = None


def _api():
    found = modules.load("connector", interface=4)
    if not found.ok or found.api is None:
        raise ValueError("the connector module with interface 4 is required")
    return found.api


def _source(legacy: chathandoffs.Place, value: str) -> chathandoffs.Handoff | None:
    path = Path(value)
    if not path.is_absolute():
        path = Path(legacy.root_dir) / path
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return None
    if resolved.parent != Path(legacy.path) or not chathandoffs.NAME.match(resolved.name):
        return None
    return chathandoffs.open_checked(legacy, resolved.name)


def _all(legacy: chathandoffs.Place) -> list[chathandoffs.Handoff]:
    try:
        names = sorted((entry.name for entry in os.scandir(legacy.path)), reverse=True)
    except OSError:
        return []
    return [found for name in names
            if chathandoffs.NAME.match(name)
            and (found := chathandoffs.open_checked(legacy, name)) is not None]


def _matching(where: chathandoffs.Place, source: chathandoffs.Handoff) -> str | None:
    try:
        names = sorted(entry.name for entry in os.scandir(where.path))
    except OSError:
        return None
    for name in names:
        if not chathandoffs.NAME.match(name):
            continue
        found = chathandoffs.open_checked(where, name)
        if found is not None and found.body == source.body:
            return found.rel
    return None


def _text(source: chathandoffs.Handoff, identifier: str) -> str:
    fields = dict(source.fields)
    fields["identifier"] = identifier
    order = [key for key in source.fields if key != "identifier"]
    insert = order.index("filed_at") if "filed_at" in order else len(order)
    order.insert(insert, "identifier")
    lines = [_fm.FENCE]
    lines.extend(f"{key}: {_fm.render(fields[key])}" for key in order)
    lines.append(_fm.FENCE)
    return "\n".join(lines) + "\n" + source.body


def plan(identifier: str, paths: list[str] | None = None, *, all_legacy: bool = False
         ) -> tuple[list[Migration], object, chathandoffs.Place]:
    api = _api()
    if api.check_identifier(identifier) is None:
        raise ValueError("identifier is invalid")
    root = pathrules.notes_root()
    legacy = chathandoffs.place(root)
    where = chathandoffs.place(root, identifier, api=api)
    if all_legacy:
        sources = _all(legacy)
    else:
        sources = []
        for value in paths or []:
            found = _source(legacy, value)
            if found is None:
                raise ValueError(f"not a checked legacy handoff directly under "
                                 f"chat-handoffs: {value}")
            sources.append(found)
    migrations = []
    for source in sources:
        name = source.rel.rsplit("/", 1)[-1]
        destination = f"{where.rel}/{name}"
        migrations.append(Migration(source.rel, destination))
    return migrations, api, where


def apply(migrations: list[Migration], where: chathandoffs.Place) -> list[Migration]:
    os.makedirs(where.path, exist_ok=True)
    legacy = chathandoffs.place(where.root_dir)
    for migration in migrations:
        source = _source(legacy, migration.source)
        if source is None:
            migration.state, migration.error = "error", "source changed or disappeared"
            continue
        matching = _matching(where, source)
        if matching is not None:
            migration.destination, migration.state = matching, "already-migrated"
            continue
        stem = migration.destination.rsplit("/", 1)[-1][:-3]
        try:
            name = handoff._put(where, stem, _text(source, where.identifier or ""),
                                float("inf"))
        except OSError as exc:
            migration.state, migration.error = "error", exc.strerror or type(exc).__name__
            continue
        migration.destination = f"{where.rel}/{name}"
        migration.state = "migrated"
    return migrations


def legacy_count() -> int:
    try:
        root = pathrules.notes_root()
        return len(_all(chathandoffs.place(root)))
    except Exception:  # noqa: BLE001 - status reports zero when the store is unavailable
        return 0


__all__ = ["Migration", "apply", "legacy_count", "plan"]
