"""The starts step: a helper Python that shipped code starts carries `-P` or `-I`."""

from __future__ import annotations

from pathlib import Path

import pytest

from moxi_dev import check, starts

REPO = Path(__file__).resolve().parents[3]
PATH = "packages/a/src/moxi_a/x.py"


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def hits(text: str) -> list[tuple[int, str]]:
    return [(found.line, found.message.split(":", 1)[0])
            for found in starts.source_findings(PATH, text)]


@pytest.mark.parametrize("line", [
    '[sys.executable, "-m", "moxi_a.watch"]',
    '(sys.executable, "-c", CODE)',
    'subprocess.run(sys.executable, "-m", "tool")',
    '[python(), "-m", "tool"]',
    '[str(paths.python()), "-m", "tool"]',
    '[_python(), "-m", "tool"]',
    '[self.venv_python(), "-c", CODE]',
    '[sys.executable] + ["-m", "tool"]',
    '[sys.executable, "-u"] + options + ["-c", CODE]',
    '(python,) + ("-m", "moxi_a.watch")',
    '[os.fspath(venv_python), "-c", CODE]',
    '[self.python, "-u", "-m", "tool"]',
    '["python3", "-m", "tool"]',
    '["py", "-3.12", "-c", CODE]',
    '[r"C:\\\\tools\\\\pythonw.exe", "-m", "tool"]',
    '[python, "-um", "tool"]',
    '[sys.executable, "-X", "utf8", "-c", CODE]',
])
def test_a_python_then_m_or_c_without_the_option_is_refused(line):
    assert hits(f"argv = {line}\n") == [(1, f"-{'c' if 'CODE' in line else 'm'} after a Python")]


@pytest.mark.parametrize("line", [
    '[sys.executable, "-P", "-m", "moxi_a.watch"]',
    '[sys.executable, "-I", "-c", CODE]',
    '[python(), "-u", "-P", "-m", "tool"]',
    '[python, "-Pm", "tool"]',
    '[sys.executable, "-P"] + ["-m", "moxi_a.watch"]',
    '[venv_python()] + ["-I"] + ["-c", CODE]',
    '[happy(), "-m", "tool"]',
    '["ssh"] + ["-m", "hmac-sha2-256"]',
    '[sys.executable, "-m", "pytest", "-q"]',
    '[python, "-m", "pytest"]',
    '["ssh", "-m", "hmac-sha2-256", "host"]',
    '["git", "-c", "user.name=t", "commit"]',
])
def test_the_option_pytest_and_other_programs_pass(line):
    assert hits(f"argv = {line}\n") == []


def test_a_python_after_the_option_needs_its_own():
    assert hits('argv = [python, "-P", "-c", CODE, python, "-m", "tool"]\n') == [
        (1, "-m after a Python")]


@pytest.mark.parametrize("line", [
    '[gate, "-m", "moxi", "run", name]',
    '(program, "-m", "moxi_services.watch")',
    '[exe, "-m", "moxi.source", "write"]',
    '[exe, "-m", __name__, "_inner"]',
    'recorded[1:4] == ("-m", "moxi", "run")',
])
def test_m_before_a_module_of_moxi_s_own_is_refused_whatever_comes_first(line):
    assert hits(f"argv = {line}\n") == [(1, "-m before a module of Moxi's own")]


@pytest.mark.parametrize("line", [
    '[gate, "-P", "-m", "moxi", "run", name]',
    '[gate, "-I", "-X", "utf8", "-m", "moxi_services.watch"]',
    '[exe, "-m", "black", "--check"]',
    '[exe, "-m", "moximus"]',
])
def test_m_before_another_module_or_after_the_option_passes(line):
    assert hits(f"argv = {line}\n") == []


@pytest.mark.parametrize("source", [
    "import multiprocessing\n",
    "import multiprocessing.pool as pool\n",
    "from multiprocessing import get_context\n",
    "from multiprocessing.pool import Pool\n",
    "from concurrent.futures import ProcessPoolExecutor\n",
    "import concurrent.futures\nconcurrent.futures.ProcessPoolExecutor(2)\n",
])
def test_a_process_pool_is_refused(source):
    assert hits(source) == [(source.count("\n"), "process pool")]


def test_a_thread_pool_passes():
    assert hits("from concurrent.futures import ThreadPoolExecutor\n"
                "import concurrent.futures\nconcurrent.futures.ThreadPoolExecutor(2)\n") == []


def test_the_hit_is_on_the_line_of_the_m_or_c():
    source = 'argv = [\n    sys.executable,\n    "-m", "tool",\n]\n'
    assert hits(source) == [(3, "-m after a Python")]


def test_a_marked_line_passes_and_a_mark_without_a_reason_is_refused():
    marked = ('argv = [sys.executable, "-m", "tool"]  # noqa: MX8 -- reads a line, '
              'starts nothing\nimport multiprocessing  # noqa: MX8 -- workers start with -P\n')
    assert hits(marked) == []
    bare = 'argv = [sys.executable, "-m", "tool"]  # noqa: MX8\n'
    assert [found.message for found in starts.source_findings(PATH, bare)] == [
        f"-m after a Python: {starts.MESSAGE} — fix: {starts.FIX}",
        "the MX8 mark gives no reason; add -- <why> after MX8"]


def test_the_message_and_the_fix():
    assert str(starts.source_findings(PATH, 'argv = [sys.executable, "-c", CODE]\n')[0]) == (
        "packages/a/src/moxi_a/x.py:1: starts: -c after a Python: a helper Python starts "
        'with -P or -I, so it runs the same from every folder — fix: put "-P" before "-m" '
        'or "-c", or mark the line')


def test_a_file_that_does_not_parse_gives_no_hit():
    assert hits('argv = [sys.executable, "-m", "tool"\n') == []


def test_the_scan_reads_shipped_python_and_leaves_vendored_code_and_tests_out(tmp_path):
    line = 'argv = [sys.executable, "-m", "tool"]\n'
    write(tmp_path, "packages/a/src/moxi_a/x.py", line)
    write(tmp_path, "packages/a/src/moxi_a/_vendor/lib.py", line)
    write(tmp_path, "packages/a/tests/test_x.py", line)
    write(tmp_path, "packages/a/scripts/x.py", line)
    assert [(found.path, found.line) for found in starts.scan(tmp_path)] == [
        ("packages/a/src/moxi_a/x.py", 1)]


def test_the_repository_s_shipped_code_passes():
    assert [str(found) for found in starts.scan(REPO)] == []


def test_the_static_pipeline_runs_the_starts_step(tmp_path, monkeypatch, capsys):
    write(tmp_path, "packages/a/src/moxi_a/x.py", 'argv = [sys.executable, "-m", "tool"]\n')
    result = check.Result()
    steps = check._Steps(tmp_path, [], (), {}, lambda *args: 0, lambda *args: [], result)
    for name in ("tags", "references", "names", "ruff", "release",
                 "pronouns", "machine", "times", "reads"):
        monkeypatch.setattr(check._Steps, name, lambda self: True)
    assert steps.static() is False
    assert result.starts == "fail"
    assert "| starts fail |" in result.line()
    assert ("moxi-dev check: packages/a/src/moxi_a/x.py:1: starts: -m after a Python"
            in capsys.readouterr().out)


def test_only_starts_prints_the_hits_under_the_paths_given(tmp_path, capsys):
    write(tmp_path, "packages/a/src/moxi_a/x.py", 'argv = [sys.executable, "-m", "tool"]\n')
    write(tmp_path, "packages/b/src/moxi_b/y.py", 'argv = [python(), "-c", CODE]\n')
    assert check.only(tmp_path, "starts", ["packages/b"]) == 1
    assert capsys.readouterr().out == (
        "packages/b/src/moxi_b/y.py:1: starts: -c after a Python: "
        f"{starts.MESSAGE} — fix: {starts.FIX}\n")
    assert check.only(tmp_path, "starts", ["packages/c"]) == 0
