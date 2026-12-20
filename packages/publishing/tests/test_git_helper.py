"""The tests' `git()` helper reads a child's output as `subprocess.run(text=True)` does,
in Python's UTF-8 mode too, where text mode reads UTF-8 whatever the locale says."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

#: Run in the child: `conftest._text` on the UTF-8 bytes a grandchild writes, against
#: what text mode reads from the same grandchild. Prints both, so a failure shows what each read.
COMPARE = r"""
import importlib.util, subprocess, sys
spec = importlib.util.spec_from_file_location("kit", sys.argv[1])
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)
writer = [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'docs/caf\\xc3\\xa9.md\\r\\nnext\\n')"]
read = subprocess.run(writer, capture_output=True).stdout
text = subprocess.run(writer, capture_output=True, text=True).stdout
print(ascii(kit._text(read)))
print(ascii(text))
"""


def test_output_is_read_as_text_mode_reads_it_in_utf8_mode_under_a_non_utf8_locale():
    # UTF-8 mode on, and a locale whose encoding is not UTF-8 where the system lets the
    # child choose one (the C locale on Linux and macOS; Windows keeps its ANSI code page).
    env = {**os.environ, "LC_ALL": "C", "PYTHONCOERCECLOCALE": "0"}
    env.pop("PYTHONUTF8", None)
    conftest = Path(__file__).with_name("conftest.py")
    done = subprocess.run([sys.executable, "-X", "utf8", "-c", COMPARE, str(conftest)],
                          capture_output=True, env=env, timeout=60)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    helper, text_mode = done.stdout.decode("ascii").splitlines()
    assert helper == text_mode == ascii("docs/caf\u00e9.md\nnext\n")
