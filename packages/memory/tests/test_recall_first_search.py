"""The recall's first search finds the same hits, in the same order, as a plain reading
of its rules: every notes directory walked on its own, every file case-folded whole,
and each part's searches run one after another.

`reference` below is that plain reading. The fixture tree holds the edges: a project
notes directory inside the root, one outside it and one reached through a link, a dot
directory, a dot file, a file past the size cap, a file that is not UTF-8, ties ordered
by path, and a keyword with letters outside ASCII."""

import os
import subprocess
import sys
import threading
import types
from pathlib import Path

import pytest

from moxi_memory import recall_brief as rb


def hit(session_id, project):
    return types.SimpleNamespace(session_id=session_id, harness="claude", time=1.7e9,
                                 project=project, snippet="s", agent_id=None)


class FakeSearch:
    """Hits by project, the first ones from the parent session, so a part asks again
    when its first answer leaves too few."""

    def __init__(self):
        own = [hit("parent", "shop")] * 60 + [hit(f"own-{i}", "shop") for i in range(12)]
        wide = ([hit("own-1", "shop"), hit("own-2", "shop")]
                + [hit(f"wide-{i}", "farm") for i in range(12)])
        self.by_project = {"shop": own, None: wide}

    def __call__(self, query, *, project=None, limit=10):
        return types.SimpleNamespace(hits=tuple(self.by_project.get(project, ()))[:limit])


def reference_notes(words, roots, *, skip=frozenset()):
    folded = [w.casefold() for w in words]
    files = []
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for name in sorted(filenames):
                if name.startswith(".") or not name.lower().endswith(rb.NOTES_SUFFIX):
                    continue
                files.append(Path(dirpath) / name)
    scored, seen = [], set(skip)
    for path in files:
        key = rb.path_key(path)
        if key in seen:
            continue
        seen.add(key)
        text = rb._note_text(path)
        if text is None:
            continue
        score = sum(1 for w in folded if w in text.casefold())
        if score:
            scored.append((-score, str(path)))
    scored.sort()
    out = []
    for _score, path in scored:
        lines = rb._note_text(Path(path)).splitlines()
        shown = [i for i, line in enumerate(lines)
                 if any(w in line.casefold() for w in folded)][:rb.NOTES_LINES]
        keep = sorted({j for i in shown for j in (i - 1, i, i + 1) if 0 <= j < len(lines)})
        out.append((path, [f"{j + 1}: {lines[j][:rb.NOTES_LINE_CHARS]}" for j in keep]))
        if len(out) >= rb.NOTES_SHOWN:
            break
    return out


def reference_sessions(words, session_id, project, limit, search, *, skip=frozenset()):
    asked = limit + 50
    while True:
        result = search(" ".join(words), project=project, limit=asked)
        kept = [h for h in result.hits
                if h.session_id != session_id and h.session_id not in skip][:limit]
        if len(kept) >= limit or len(result.hits) < asked or asked >= rb.SEARCH_ASK_MAX:
            return kept
        asked = min(asked * 4, rb.SEARCH_ASK_MAX)


def reference(found, session_id, hits, search):
    """[(part name, session ids, notes shown)] of a plain first search."""
    words = found.keywords

    def part(name, project, dirs, *, skip_sessions=frozenset(), skip_notes=frozenset()):
        ids = [h.session_id for h in reference_sessions(
            words, session_id, project, hits, search, skip=skip_sessions)]
        return name, ids, reference_notes(words, dirs, skip=skip_notes)

    if found.scope == rb.PROJECT:
        return [part(rb.PROJECT_PART, found.project, found.notes_dirs)]
    if found.scope == rb.EVERYWHERE:
        return [part(rb.BEYOND_PART, None, found.notes_dirs)]
    own = part(rb.PROJECT_PART, found.project,
               [found.project_dir] if found.project_dir else [])
    root = [found.notes_root] if found.notes_root else []
    beyond = part(rb.BEYOND_PART, None, root, skip_sessions=frozenset(own[1]),
                  skip_notes=frozenset(rb.path_key(p) for p, _ in own[2]))
    return [own, beyond]


def write(path, text, *, raw=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        path.write_bytes(raw)
    else:
        path.write_text(text, encoding="utf-8")


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A notes root with a project directory inside it, and one outside it."""
    monkeypatch.setattr(rb, "NOTES_FILE_MAX_BYTES", 400)
    root = tmp_path / "notes"
    inside = root / "home" / "shop"
    outside = tmp_path / "elsewhere" / "shop"
    files = {
        inside / "lock.md": "The ingest LOCK stalled.\nThe Café closed.\n",
        inside / "deep" / "a.md": "lock\n",
        inside / "deep" / "b.md": "lock ingest\n",
        inside / "z.md": "Ingest only\n",
        inside / "e.md": "the ingest lock stall, again\n",
        root / "farm" / "lock.md": "LOCK and ingest and stall\n",
        root / "farm" / "cafe.md": "CAFÉ lock\n",
        root / "farm" / "plain.md": "nothing here\n",
        root / "farm" / "big.md": "lock ingest stall " * 40,
        root / ".hidden" / "lock.md": "lock ingest stall\n",
        root / "farm" / ".dot.md": "lock ingest stall\n",
        root / "farm" / "notes.txt": "lock ingest stall\n",
        root / "a.md": "ingest\n",
        root / "b.md": "stall\n",
        root / "c.md": "lock\n",
        outside / "out.md": "lock ingest stall café\n",
        outside / "two.md": "lock\n",
    }
    for path, text in files.items():
        write(path, text)
    write(root / "farm" / "latin.md", "", raw="lock ingest stall caf\xe9\n".encode("latin-1"))
    return types.SimpleNamespace(root=root, inside=inside, outside=outside)


def check_same(tree, project_dir, scope, prompt="ingest lock stall café"):
    search = FakeSearch()

    def places(cwd, override):
        return str(project_dir) if project_dir else None, str(tree.root)

    found = rb.prefetch(prompt, session_id="parent", cwd="/work/shop", notes_dir=None,
                        scope=scope, hits=8, search=search, places=places)
    want = reference(found, "parent", 8, search)
    got = [(p.name, [h.session_id for h in p.hits], p.notes) for p in found.parts]
    assert got == want
    return found


@pytest.fixture(autouse=True)
def shop(monkeypatch):
    monkeypatch.setattr("moxi_memory.labels.project_label", lambda cwd: "shop")


@pytest.mark.parametrize("scope", [rb.PROJECT, rb.EVERYWHERE, rb.PROJECT_FIRST])
def test_a_project_notes_dir_inside_the_root(tree, scope):
    found = check_same(tree, tree.inside, scope)
    assert found.notes
    shown = [path for path, _ in found.notes]
    assert not any(".hidden" in p or "big.md" in p or "latin.md" in p for p in shown)


@pytest.mark.parametrize("scope", [rb.PROJECT, rb.EVERYWHERE, rb.PROJECT_FIRST])
def test_a_project_notes_dir_outside_the_root(tree, scope):
    found = check_same(tree, tree.outside, scope)
    assert found.notes


@pytest.mark.parametrize("scope", [rb.PROJECT, rb.EVERYWHERE, rb.PROJECT_FIRST])
def test_a_project_notes_dir_under_a_dot_name(tree, scope):
    hidden = tree.root / ".hidden"
    found = check_same(tree, hidden, scope)
    if scope != rb.EVERYWHERE:
        assert found.parts[0].notes


@pytest.mark.parametrize("scope", [rb.PROJECT, rb.EVERYWHERE, rb.PROJECT_FIRST])
def test_a_project_notes_dir_reached_through_a_link(tree, scope):
    link = tree.root / "linked"
    try:
        link.symlink_to(tree.inside, target_is_directory=True)
    except OSError:
        pytest.skip("this system makes no directory links here")
    check_same(tree, link, scope)


@pytest.mark.parametrize("scope", [rb.PROJECT, rb.EVERYWHERE, rb.PROJECT_FIRST])
def test_a_linked_notes_file_counts_once(tree, scope):
    try:
        (tree.inside / "again.md").symlink_to(tree.root / "farm" / "lock.md")
    except OSError:
        pytest.skip("this system makes no file links here")
    check_same(tree, tree.inside, scope)


@pytest.mark.parametrize("scope", [rb.PROJECT, rb.EVERYWHERE, rb.PROJECT_FIRST])
def test_the_project_notes_dir_is_the_root(tree, scope):
    check_same(tree, tree.root, scope)


def test_no_project_notes_dir_and_no_root(tree):
    check_same(tree, None, rb.PROJECT_FIRST)
    search = FakeSearch()
    found = rb.prefetch("ingest lock", session_id="parent", cwd="/work/shop",
                        notes_dir=None, scope=rb.PROJECT_FIRST, hits=8, search=search,
                        places=lambda cwd, override: (str(tree.inside), None))
    assert found.part(rb.BEYOND_PART).notes == []
    assert found.part(rb.PROJECT_PART).notes


def test_a_keyword_outside_ascii_matches_with_case_ignored(tree):
    found = check_same(tree, tree.inside, rb.EVERYWHERE, prompt="CAFÉ")
    assert {Path(path).name for path, _ in found.notes} == {"cafe.md", "lock.md"}


def test_a_keyword_that_folds_to_ascii_still_matches_its_own_spelling(tmp_path):
    for name, text in (("a.md", "die Straße\n"), ("b.md", "STRASSE\n"),
                       ("c.md", "strasse\n"), ("d.md", "STRAẞE\n")):
        (tmp_path / name).write_text(text, encoding="utf-8")
    found, _ = rb._scan(rb._Words(["Straße"]), [str(tmp_path)])
    assert [Path(note.path).name for note in found] == ["a.md", "b.md", "c.md", "d.md"]
    assert reference_notes(["Straße"], [str(tmp_path)]) == rb._shown(
        found, rb._Words(["Straße"]))[:rb.NOTES_SHOWN]


def test_the_project_part_shows_its_own_paths_and_the_rest_skips_them(tree):
    found = check_same(tree, tree.inside, rb.PROJECT_FIRST)
    own = [path for path, _ in found.part(rb.PROJECT_PART).notes]
    beyond = [path for path, _ in found.part(rb.BEYOND_PART).notes]
    assert own and all(path.startswith(str(tree.inside)) for path in own)
    assert not set(own) & set(beyond)


def test_a_failed_search_is_said_and_the_notes_still_read(tree):
    def broken(query, *, project=None, limit=10):
        raise RuntimeError("index locked")

    found = rb.prefetch("ingest lock", session_id="parent", cwd="/work/shop",
                        notes_dir=None, scope=rb.PROJECT_FIRST, hits=8, search=broken,
                        places=lambda cwd, override: (str(tree.inside), str(tree.root)))
    assert [p.error for p in found.parts] == ["index locked", "index locked"]
    assert found.part(rb.PROJECT_PART).notes


def test_a_letter_that_folds_to_ascii_no_longer_matches_an_ascii_keyword(tmp_path):
    (tmp_path / "kelvin.md").write_text("300 \u212a\n", encoding="utf-8")
    words = rb._Words(["k"])
    assert words.score(tmp_path / "kelvin.md") == 0


def test_a_first_search_left_waiting_keeps_no_thread_that_holds_the_process(tree):
    gate = threading.Event()

    def stuck(query, *, project=None, limit=10):
        gate.wait(30.0)
        return types.SimpleNamespace(hits=())

    caller = threading.Thread(target=rb.prefetch, args=("ingest lock",), kwargs=dict(
        session_id="parent", cwd="/work/shop", notes_dir=None, scope=rb.PROJECT_FIRST,
        hits=8, search=stuck,
        places=lambda cwd, override: (str(tree.inside), str(tree.root))), daemon=True)
    try:
        caller.start()
        caller.join(0.5)
        assert caller.is_alive()
        workers = [t for t in threading.enumerate()
                   if t.name.startswith("recall-first-search-")]
        assert workers and all(t.daemon for t in workers)
    finally:
        gate.set()
        caller.join(30.0)


SCRIPT = """
import sys, threading, time, types
from moxi_memory import recall_brief as rb

def stuck(query, *, project=None, limit=10):
    time.sleep(60)

caller = threading.Thread(target=rb.prefetch, args=("ingest lock",), kwargs=dict(
    session_id="parent", cwd=sys.argv[1], notes_dir=None, scope=rb.PROJECT_FIRST, hits=8,
    search=stuck, places=lambda cwd, override: (None, None)), daemon=True)
caller.start()
caller.join(0.2)
print("left", caller.is_alive(), flush=True)
"""


def test_a_process_that_stops_waiting_on_its_first_search_ends_on_time(tmp_path):
    done = subprocess.run([sys.executable, "-c", SCRIPT, str(tmp_path)],
                          capture_output=True, text=True, timeout=20)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "left True"
