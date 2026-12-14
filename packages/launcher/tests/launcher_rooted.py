"""Absolute paths used by launcher tests on POSIX and Windows."""

from __future__ import annotations

import os


def rooted(path: str) -> str:
    """Return a root-relative test path as an absolute path on this system."""
    return os.path.abspath(path)
