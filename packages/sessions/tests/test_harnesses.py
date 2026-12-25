"""Every per-harness dispatch names every harness sessions reads."""

from __future__ import annotations

from pathlib import Path

import pytest

from moxi_sessions import archives, catalog, cli, doctor, find, read, resume, retention, source, view
from moxi_sessions.connector import reading
from moxi_sessions.shape import HARNESSES, OPENCODE
from moxi_sessions.source import Source
from moxi_sessions.testing import OpenCodeDb


def test_every_per_harness_table_names_every_harness():
    expected = set(HARNESSES)
    tables = (
        source.ROOT_KEYS,
        source.FILE_HEADERS,
        find._PROBES,
        find.SOURCE_READERS,
        find.SUBAGENT_READERS,
        read.MAPPERS,
        read.FEEDS,
        archives.ARCHIVE_KEYS,
        resume.LINES,
        doctor.NAMES,
        cli.RECORD,
        reading.WHOLE_LISTINGS,
    )

    assert all(set(table) == expected for table in tables)


def test_the_catalog_gathers_every_harness(tmp_path: Path):
    roots = {harness: tmp_path / harness for harness in HARNESSES}
    for root in roots.values():
        root.mkdir()
    roots[OPENCODE] = OpenCodeDb(tmp_path / "db").write()
    gathered = catalog.Catalog(roots).gather()
    assert set(gathered.listed) == set(HARNESSES)


@pytest.mark.parametrize("call", [
    lambda path: source.root("unknown", {}),
    lambda path: source.file_header(Source("unknown", str(path), "session"), None, 0),
    lambda path: find.find("unknown", "session", root=path),
    lambda path: find.sources("unknown", root=path),
    lambda path: find.corpus("unknown"),
    lambda path: find.subagents(Source("unknown", str(path), "session")),
    lambda path: read.records(Source("unknown", str(path), "session")),
    lambda path: read.records_back(Source("unknown", str(path), "session")),
    lambda path: read.records_since(Source("unknown", str(path), "session")),
    lambda path: read.window(Source("unknown", str(path), "session")),
    lambda path: archives.archive_dirs("unknown"),
    lambda path: doctor.check("unknown"),
])
def test_an_unknown_harness_never_falls_through(call, tmp_path: Path):
    with pytest.raises(ValueError, match="not a harness sessions reads"):
        call(tmp_path)
