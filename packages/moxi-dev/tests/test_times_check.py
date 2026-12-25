"""The static check that keeps shown moments on the shared formatter."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from moxi_dev import check, times
from test_check import silent  # noqa: F401 -- a fixture


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def shapes(path: str, text: str) -> list[str]:
    return [hit.shape for hit in times.source_hits(path, text)[0]]


def test_python_local_zone_shapes_are_hits():
    source = """\
import time
from datetime import date, datetime
time.localtime(at)
time.ctime(at)
time.asctime(parts)
time.strftime('%H:%M', parts)
datetime.fromtimestamp(at)
date.fromtimestamp(at)
datetime.now()
date.today()
value.astimezone()
"""
    assert shapes("packages/a/src/moxi_a/x.py", source) == ["local zone"] * 9


def test_python_zoned_reads_and_compact_machine_formats_pass():
    source = """\
from datetime import UTC, datetime
datetime.fromtimestamp(at, UTC)
datetime.now(UTC)
value.astimezone(UTC)
value.strftime('%Y%m%d')
value.strftime('%H%M%S')
value.strftime('%Y-%m-%d')
"""
    found = times.source_hits("packages/a/src/moxi_a/x.py", source)[0]
    assert [(hit.line, hit.shape) for hit in found] == [(7, "format directive")]


def test_python_format_and_stamp_shapes_are_hits():
    source = """\
one = value.strftime('%Y-%m-%d %H:%M')
two = f'{row.updated_at}'
three = '{}'.format(row.created)
four = ('created', row.created)
five = f'{row.updated_at:.3f}'
six = f'{row.updated_at!r}'
shown = moxi.times.moment(row.updated_at)
seven = f'{shown}'
eight = format(value, '%Y-%m-%d')
nine = f'{row.updated_at:%H:%M}'
ten = 'created %s' % row.created
eleven = row.updated_at.isoformat()[:16]
"""
    found = times.source_hits("packages/a/src/moxi_a/x.py", source)[0]
    assert [(hit.line, hit.shape) for hit in found] == [
        (1, "format directive"),
        (2, "stamp in text"),
        (3, "stamp in text"),
        (4, "stamp in text"),
        (9, "format directive"),
        (10, "format directive"),
        (11, "stamp in text"),
        (12, "stamp cut"),
    ]


def test_each_assignment_to_a_formatted_local_must_be_safe():
    source = """\
def safe(row, other):
    updated_at = moxi.times.moment(row.updated_at)
    if other:
        updated_at = 'never'
    return f'{updated_at}'

def unsafe(row, other):
    updated_at = moxi.times.moment(row.updated_at)
    if other:
        updated_at = row.updated_at
    return f'{updated_at}'
"""
    found = times.source_hits("packages/a/src/moxi_a/x.py", source)[0]
    assert [(hit.line, hit.shape) for hit in found] == [(11, "stamp in text")]


def test_nested_scope_assignments_do_not_change_a_local_safety():
    source = """\
def safe(row):
    updated_at = moxi.times.moment(row.updated_at)
    def inner():
        updated_at = row.updated_at
        return updated_at
    return f'{updated_at}'

def unsafe(row):
    updated_at = row.updated_at
    def inner():
        updated_at = moxi.times.moment(row.updated_at)
        return updated_at
    return f'{updated_at}'
"""
    found = times.source_hits("packages/a/src/moxi_a/x.py", source)[0]
    assert [(hit.line, hit.shape) for hit in found] == [(13, "stamp in text")]


def test_typescript_shapes_and_number_locale_exemption():
    source = """\
const a = date.getHours()
const b = date.toLocaleTimeString()
const c = new Intl.DateTimeFormat('en-US')
const d = date.toISOString().slice(0, 16)
const e = `${row.updatedAt}`
const f = `${show(row.updatedAt)}`
const g = ['Jan', 'Feb']
const h = n.toLocaleString('en-US')
const i = date.toLocaleString()
const j = value.slice(0, 10)
"""
    found = times.source_hits("packages/a/web/src/x.ts", source)[0]
    assert [(hit.line, hit.shape) for hit in found] == [
        (1, "Date parts"),
        (2, "platform time format"),
        (3, "platform time format"),
        (4, "platform time format"),
        (5, "stamp in text"),
        (7, "month or weekday table"),
        (9, "platform time format"),
        (10, "stamp cut"),
    ]


def test_marks_exempt_a_hit_and_a_bare_mark_is_reported():
    source = """\
one = time.localtime(at)  # noqa: MX7 -- a stored day key
two = time.localtime(at)  # noqa: MX7
"""
    found, bare = times.source_hits("packages/a/src/moxi_a/x.py", source)
    assert found == [times.Hit("packages/a/src/moxi_a/x.py", 2, "local zone",
                               "two = time.localtime(at)  # noqa: MX7")]
    assert bare == {2}


def test_the_two_formatter_sources_are_exempt(tmp_path):
    write(tmp_path, "packages/moxi/src/moxi/times.py", "time.localtime(at)\n")
    write(tmp_path, "packages/ui/web/src/times.ts", "date.getHours()\n")
    assert times.scan(tmp_path) == []


def test_tests_kits_vendor_code_and_declarations_are_not_shipped_sources(tmp_path):
    for rel in (
            "packages/a/src/moxi_a/tests/x.py",
            "packages/a/src/moxi_a/testing/x.py",
            "packages/a/src/moxi_a/_vendor/x.py"):
        write(tmp_path, rel, "time.localtime(at)\n")
    write(tmp_path, "packages/a/web/src/client.d.ts", "date.getHours()\n")
    assert times.scan(tmp_path) == []


def test_pending_rows_match_as_a_multiset_and_stale_rows_fail(tmp_path):
    rel = "packages/a/src/moxi_a/x.py"
    line = "shown = f'{row.updated_at}'"
    write(tmp_path, rel, f"{line}\n{line}\n")
    row = f"{rel}: {line}"
    write(tmp_path, "packages/a/times-pending.txt", f"{row}\n{row}\n")
    assert times.scan(tmp_path) == []

    write(tmp_path, rel, f"{line}\n")
    assert times.scan(tmp_path) == [
        times.Finding("packages/a/times-pending.txt", 1,
                      "stale pending row — fix: remove the row")]


def test_a_hit_without_a_pending_row_names_the_shape_and_fix(tmp_path):
    write(tmp_path, "packages/a/src/moxi_a/x.py", "shown = f'{row.updated_at}'\n")
    finding = times.scan(tmp_path)
    assert len(finding) == 1
    assert str(finding[0]).endswith(
        "time: stamp in text — fix: call moxi.times.<form> (times.<form> on a page), "
        "or mark the line `# noqa: MX7 -- <why>`")


def test_a_scoped_check_refuses_a_pending_list_that_grew(tmp_path, monkeypatch):
    rel = "packages/a/src/moxi_a/x.py"
    line = "shown = f'{row.updated_at}'"
    write(tmp_path, rel, f"{line}\n{line}\n")
    row = f"{rel}: {line}"
    write(tmp_path, "packages/a/times-pending.txt", f"{row}\n{row}\n")
    monkeypatch.setattr(times, "_base_rows",
                        lambda root, base: {"packages/a/times-pending.txt": 1})
    assert times.scan(tmp_path, "main") == [
        times.Finding("packages/a/times-pending.txt", 1,
                      "pending list grew from 1 to 2 rows — fix: switch the added line "
                      "through the shared formatter")]


def test_the_static_pipeline_runs_the_shown_time_step(tmp_path, monkeypatch, capsys):
    write(tmp_path, "packages/a/src/moxi_a/x.py", "shown = f'{row.updated_at}'\n")
    result = check.Result()
    steps = check._Steps(tmp_path, [], (), {}, lambda *args: 0, lambda *args: [], result)
    for name in ("tags", "references", "names", "ruff", "release",
                 "pronouns", "machine", "reads"):
        monkeypatch.setattr(check._Steps, name, lambda self: True)
    assert steps.static() is False
    assert result.shown_times == "fail"
    assert "moxi-dev check: packages/a/src/moxi_a/x.py:1: time:" in capsys.readouterr().out


def test_local_zone_reads_through_an_imported_name_are_hits():
    source = """\
import datetime as dt
import time as _time
from datetime import datetime as Moment
from time import localtime
dt.date.today()
dt.datetime.now()
dt.datetime.today()
Moment.now()
_time.strftime('%H:%M')
localtime(at)
dt.datetime.now(dt.UTC)
dt.datetime.fromtimestamp(at, tz=dt.UTC)
"""
    found = times.source_hits("packages/a/src/moxi_a/x.py", source)[0]
    assert [(hit.line, hit.shape) for hit in found] == [
        (line, "local zone") for line in range(5, 11)]


def test_python_shapes_the_first_tests_leave_out():
    source = """\
datetime.today()
datetime.fromtimestamp(at, tz=UTC)
value.strftime('%Y-%m-%dT%H:%M:%SZ')
f'{row.get("updated_at")}'
f'{store.stamp()}'
"""
    found = times.source_hits("packages/a/src/moxi_a/x.py", source)[0]
    assert [(hit.line, hit.shape) for hit in found] == [
        (1, "local zone"), (4, "stamp in text"), (5, "stamp in text")]


def test_a_stamp_behind_an_or_fallback_is_a_hit():
    source = """\
f'last pushed {seen.made or "never"}'
f'last pushed {label or seen.made}'
f'{name or "none"}'
f'last pushed {moxi.times.moment(seen.made) if seen.made else "never"}'
"""
    found = times.source_hits("packages/a/src/moxi_a/x.py", source)[0]
    assert [(hit.line, hit.shape) for hit in found] == [
        (1, "stamp in text"), (2, "stamp in text")]


def test_every_named_directive_and_a_format_template_spec_are_hits():
    source = """\
value.strftime('%T')
value.strftime('%R')
value.strftime('%F')
value.strftime('%D')
value.strftime('%e %b')
value.strftime('%k')
value.strftime('%l %p')
value.strftime('%r')
'{:%H:%M}'.format(value)
'{0:%Y%m%d}'.format(value)
'{:>8}'.format(name)
"""
    found = times.source_hits("packages/a/src/moxi_a/x.py", source)[0]
    assert [(hit.line, hit.shape) for hit in found] == [
        (line, "format directive") for line in range(1, 10)]


def test_a_machine_run_exempts_only_a_format_made_wholly_of_machine_runs():
    source = """\
value.strftime('%Y%m%d %H:%M')
value.strftime('%d %b %Y, T%H')
value.strftime('%H%M%S on %d %b')
value.strftime('%Y%m%d-%H%M%S')
value.strftime('%Y%m%dT%H%M%SZ')
value.strftime('%Y-%m-%dT%H:%M:%S.%f')
f'{value:%Y-%m-%dT%H:%M:%SZ}'
"""
    found = times.source_hits("packages/a/src/moxi_a/x.py", source)[0]
    assert [(hit.line, hit.shape) for hit in found] == [
        (1, "format directive"), (2, "format directive"), (3, "format directive")]


def test_a_compact_run_exempts_only_numeric_date_and_time_directives():
    source = """\
value.strftime('%I%p')
value.strftime('%l%p')
value.strftime('%b%d')
value.strftime('%a%H')
value.strftime('%Y%m%d')
value.strftime('%H%M%S')
"""
    found = times.source_hits("packages/a/src/moxi_a/x.py", source)[0]
    assert [(hit.line, hit.shape) for hit in found] == [
        (1, "format directive"), (2, "format directive"),
        (3, "format directive"), (4, "format directive")]


def test_typescript_shapes_the_first_tests_leave_out():
    source = """\
const a = { hour12: true }
const b = { dateStyle: 'short' }
const c = new Intl.RelativeTimeFormat('en')
const d = stamp.replace('T', ' ')
const e = stamp.slice(11)
const f = `${row.startedAt()}`
const g = date.toLocaleString(
  'en-US', { hour: 'numeric' })
const h = n.toLocaleString(
  'en-US')
const i = ['January', 'February']
const j = ['Sunday', 'Monday']
const k = ['Monday', 'Tuesday']
"""
    found = times.source_hits("packages/a/web/src/x.ts", source)[0]
    assert [(hit.line, hit.shape) for hit in found] == [
        (1, "platform time format"),
        (2, "platform time format"),
        (3, "platform time format"),
        (4, "stamp cut"),
        (5, "stamp cut"),
        (6, "stamp in text"),
        (7, "platform time format"),
        (11, "month or weekday table"),
        (12, "month or weekday table"),
        (13, "month or weekday table"),
    ]


def test_a_checkout_under_a_parent_named_like_a_left_out_one_is_read(tmp_path):
    for parent in ("tests", "testing", "_vendor"):
        root = tmp_path / parent / "repo"
        write(root, "packages/a/src/moxi_a/x.py", "time.localtime(at)\n")
        assert [finding.path for finding in times.scan(root)] == [
            "packages/a/src/moxi_a/x.py"]


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
                    "-c", "commit.gpgsign=false", *args],
                   cwd=root, check=True, capture_output=True)


def _grown_branch(root: Path, *, check_at_base: bool) -> None:
    rel = "packages/a/src/moxi_a/x.py"
    line = "shown = f'{row.updated_at}'"
    if check_at_base:
        write(root, "packages/moxi-dev/src/moxi_dev/times.py", "# the check\n")
    write(root, rel, f"{line}\n")
    write(root, "packages/a/times-pending.txt", f"{rel}: {line}\n")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "base")
    _git(root, "checkout", "-qb", "work")
    write(root, rel, f"{line}\n{line}\n")
    write(root, "packages/a/times-pending.txt", f"{rel}: {line}\n" * 2)
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "grow")


def test_a_scoped_check_reads_the_merge_base_with_git(tmp_path):
    _grown_branch(tmp_path, check_at_base=True)
    assert times.scan(tmp_path, "main") == [
        times.Finding("packages/a/times-pending.txt", 1,
                      "pending list grew from 1 to 2 rows — fix: switch the added line "
                      "through the shared formatter")]


def test_the_growth_comparison_is_skipped_before_the_check_exists_at_the_base(tmp_path):
    _grown_branch(tmp_path, check_at_base=False)
    assert times.scan(tmp_path, "main") == []


@pytest.mark.parametrize("start", ["merge-base", "ls-tree", "show"])
def test_a_silent_git_at_the_base_is_not_a_base_without_the_check(tmp_path, silent, start):
    _grown_branch(tmp_path, check_at_base=True)
    silent(start)
    with pytest.raises(OSError, match=f"^git {start} .*git gave no answer in 600 seconds$"):
        times.scan(tmp_path, "main")


def test_a_base_whose_tree_git_cannot_read_is_not_a_base_without_the_check(tmp_path):
    _grown_branch(tmp_path, check_at_base=True)
    tree = subprocess.run(["git", "rev-parse", "main^{tree}"], cwd=tmp_path, check=True,
                          capture_output=True, text=True).stdout.strip()
    lost = tmp_path / ".git" / "objects" / tree[:2] / tree[2:]
    lost.chmod(0o600)
    lost.unlink()
    with pytest.raises(OSError, match="^git ls-tree "):
        times.scan(tmp_path, "main")


def test_a_package_dir_named_outside_ascii_is_compared_with_its_own_list(tmp_path):
    (tmp_path / "packages").mkdir()
    write(tmp_path, "packages/é/times-pending.txt", "a row\n")
    _grown_branch(tmp_path, check_at_base=True)
    assert times._base_rows(tmp_path, "main") == {
        "packages/a/times-pending.txt": 1, "packages/é/times-pending.txt": 1}
