"""Rules for the adapter and launch body shared by turns-hosted sessions."""

from __future__ import annotations

import ast
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_comms.adapters import hosted, hosted_wrapper


HOSTED_MODULES = (hosted, hosted_wrapper)
SHARED_MODULES = ("harness.py", "binding.py", "word.py", "session.py", "headless.py")
SOURCES = ("startup", "resume", "compact", "clear")


def module_tree(module) -> ast.Module:
    return ast.parse(Path(module.__file__).read_text(encoding="utf-8"))


@pytest.mark.parametrize("module", HOSTED_MODULES)
def test_the_hosted_body_carries_no_harness_name_as_data(module):
    """A harness difference belongs in its concrete module, not in shared branches."""
    names = {"claude", "codex", "opencode"}
    strings = [node.value.casefold() for node in ast.walk(module_tree(module))
               if isinstance(node, ast.Constant) and isinstance(node.value, str)]
    assert not [(name, text) for name in names for text in strings if name in text]


def _assigned_names(target) -> set[str]:
    if isinstance(target, ast.Name):
        return {target.id}
    if isinstance(target, (ast.Tuple, ast.List)):
        found = set()
        for item in target.elts:
            found.update(_assigned_names(item))
        return found
    if isinstance(target, ast.Starred):
        return _assigned_names(target.value)
    return set()


def top_level_definitions(path: Path) -> set[str]:
    names = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                names.update(_assigned_names(target))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names - {"__all__"}


def test_top_level_definitions_reads_tuple_targets(tmp_path):
    sample = tmp_path / "sample.py"
    sample.write_text("ONE, TWO = 1, 2\n[THREE, *FOUR] = [3, 4]\n", encoding="utf-8")
    assert top_level_definitions(sample) == {"ONE", "TWO", "THREE", "FOUR"}
    assert "SOURCE_CLEAR" in top_level_definitions(Path(hosted.__file__).parent / "harness.py")


def test_the_hosted_adapter_does_not_redefine_an_existing_shared_piece():
    adapters_dir = Path(hosted.__file__).parent
    defined = top_level_definitions(Path(hosted.__file__))
    overlaps = {name: sorted(defined & top_level_definitions(adapters_dir / name))
                for name in SHARED_MODULES}
    assert overlaps == {name: [] for name in SHARED_MODULES}


def ready_adapter(*, turn_open: bool):
    adapter = object.__new__(hosted.HostedAdapter)
    adapter._lock = threading.RLock()
    adapter._first_resume_unseen = False
    adapter._own_turned = True
    adapter.resume = None
    adapter.thread_id = "session-old"
    adapter.turn_open = turn_open
    adapter.active_turn_id = "turn-open" if turn_open else None
    adapter._born_with = {"fixed": "value"}
    adapter.agent = SimpleNamespace(qualified="worker@project")
    events = []
    adapter._record_write = lambda session_id, fields: events.append(
        ("record", session_id, fields))
    adapter.owed_session_changed = lambda source, session_id: events.append(
        ("owed", source, session_id))
    adapter.report_ready = lambda source: events.append(("ready", source))
    adapter.report_refresh = lambda: events.append(("refresh",))
    return adapter, events


@pytest.mark.parametrize("turn_open", [False, True], ids=["idle", "open-turn"])
@pytest.mark.parametrize("source", SOURCES)
def test_each_ready_source_with_and_without_an_open_turn(source, turn_open):
    adapter, events = ready_adapter(turn_open=turn_open)

    adapter._ready(source, "session-new")

    if source == "clear":
        assert adapter.thread_id == "session-new"
        assert adapter._own_turned is False
        assert adapter.turn_open is False and adapter.active_turn_id is None
        assert events == [
            ("record", "session-new", {"fixed": "value"}),
            ("owed", "clear", "session-new"),
            ("ready", "clear"),
        ]
    elif source == "resume":
        assert events == [("owed", "resume", "session-new"), ("ready", "resume")]
        assert adapter.thread_id == "session-old" and adapter.turn_open is turn_open
    elif source == "compact":
        assert events == [("ready", "compact")]
        assert adapter.thread_id == "session-old" and adapter.turn_open is turn_open
    else:
        assert events == []
        assert adapter.thread_id == "session-old" and adapter.turn_open is turn_open


def test_a_repeated_clear_ready_is_not_reported_twice():
    adapter, events = ready_adapter(turn_open=False)
    adapter.thread_id = "session-new"

    adapter._ready("clear", "session-new")

    assert events == []
