"""Run turns' Codex host in this process, with its own pid recorded first.

    python run_codex_host.py --cwd DIR [the host's flags]...

For tests only: `codex_host.main` runs with the flags given, as the installed entry runs
it, its refusal of this system included. With `FAKE_CODEX_DIR` set the host's own pid is
written first as a `host` event (`fake_codex.event`), so a test on Windows, where a
virtual environment's `python.exe` starts the real interpreter as its child, knows the
host's process.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fake_codex  # noqa: E402 - found beside this script
from moxi_turns import codex_host  # noqa: E402


def main(argv: list[str]) -> int:
    fake_codex.event("host")
    return codex_host.main(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
