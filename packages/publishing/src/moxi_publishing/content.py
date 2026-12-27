"""The content piece, `publishing/content`, and `moxi publishing scan`: the text a clean or
public repo holds.

The piece runs on pre-commit, fail closed, order 50. It scans what the commit adds, as
repo's shared reader (`moxi_repo.api.read_added`) reads the index: with every attribute,
diff driver, text conversion and colour turned off, and renames off, so a moved file is
read whole and no attribute hides a file. Each added line is a `(path, line, text)`
triple, and each new path's name one more triple at `@path`. The triples go through secrets' `credentials` and `private-names` sets
and then the provenance rules that apply to files. Any hit refuses the commit, named
`path:line: set/rule`; a provenance hit is shown with its line, a secrets hit never is.
The refusal names the key of the first hit's declared reason (a credential, a private
name, a provenance text, or any of them in a new path's name) for the git hooks' history,
and hands over no file and no line: what it prints quotes what it refuses.

A merge is judged by its own lines only: a line counts as added when it is added against
every parent, as git's combined diff marks it, and a path as new when no parent has it.
What a merge brings in from its other parents was judged when those commits were made,
and again when they are pushed; scanning it again would refuse text already public that
nobody can change.

The allowlists are read from what is judged, the index: `.secrets-allow` (credentials
lines, through secrets' `Allowlist.from_text`) and `.residue-allow` (provenance texts),
with the private file `secrets-allow-private` in the repo's common git directory. A line
of `.residue-allow` is `path TAB exact text TAB why`: the provenance hit of that exact
text in that file stands (`@path` for a path name). `.residue-allow` itself is not read
by the provenance rules, since it spells the texts it lets stand.

`scan_tree` is `moxi publishing scan`: every file of a commit's tree, read as git stores
it, and every path name, judged the same way with the allowlists of that tree.

`FileChange` and `parse_patch` are repo's patch reader's, still importable from here.

Standard library only at import; repo's reader, secrets and the rules load when a scan
runs.
"""

from __future__ import annotations

#: The piece's declaration, read through the entry point `publishing.content`.
CONTENT = {
    "event": "pre-commit",
    "target": "moxi_publishing.content:pre_commit",
    "fail": "closed",
    "order": 50,
    "doc": "In a clean or public repo, refuse a commit that adds a credential, a private "
           "name or a provenance pointer.",
    "reasons": {
        "credential": "an added line holds a credential",
        "no-flag": "the repo is marked neither clean nor public",
        "path-name": "a new file's name holds a credential, a private name or a provenance "
                     "pointer",
        "private-name": "an added line holds a private name",
        "provenance": "an added line holds a provenance pointer",
        "unscannable": "what the commit adds could not be scanned",
    },
}

PIECE_ID = "publishing/content"
#: The secrets sets a file is scanned with, and those of a scan without the private list.
SETS = ("credentials", "private-names")
CI_SETS = ("credentials",)
#: The allowlist files at a repo's root, and the private one in its common git directory.
PUBLIC_ALLOW = ".secrets-allow"
RESIDUE_ALLOW = ".residue-allow"
PRIVATE_ALLOW = "secrets-allow-private"
#: The path a new path's name is scanned at, and an allowlist line names.
NAME_PATH = "@path"
#: How much of a line a provenance refusal shows.
SHOWN_CHARS = 100

#: git's option that makes a read ignore `refs/replace/*`. A push sends the objects
#: themselves, so every read here sees those, not a local stand-in.
NO_REPLACE = "--no-replace-objects"

#: The names repo's reader owns, which this module still answers for.
_REPO_NAMES = ("FileChange", "parse_patch")


class ScanError(Exception):
    """A read the scan needs failed: a git call, or text git wrote that isn't a patch."""


def __getattr__(name: str):
    if name in _REPO_NAMES:
        from moxi_repo import api

        return getattr(api, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# -- reading what is added ------------------------------------------------------------------

def _command(args) -> str:
    """How a failed read names its git command: `diff --cached` for the index's diff."""
    if args[0] == "diff" and "--cached" in args:
        return "diff --cached"
    return args[0]


def added(git, **source):
    """repo's `read_added` with `source` (its source and `want`), through
    `git(*args, stdin_data=)`, which runs git in the repo with bytes on stdout and
    replacement refs off. A failed read raises `ScanError` worded `git <command> failed:
    <git's first line>`."""
    from moxi_repo.api import ReadError, read_added

    last = []

    def run(*args, stdin_data=None, binary=True):
        if args[:1] == (NO_REPLACE,):
            args = args[1:]  # `git` puts it there already
        done = git(*args, stdin_data=stdin_data)
        last[:] = [(args, done)]
        return done

    try:
        return read_added(run, **source)
    except ReadError as exc:
        if last and last[0][1].returncode != 0:
            args, done = last[0]
            raise ScanError(f"git {_command(args)} failed: "
                            f"{_first_line(done.stderr)}") from None
        raise ScanError(str(exc)) from None


# -- the allowlists -------------------------------------------------------------------------

def residue_allowed(text: str | bytes | None, where: str = RESIDUE_ALLOW
                    ) -> frozenset[tuple[str, str]]:
    """The (path, exact text) pairs of a `.residue-allow` text. A line that is not blank,
    not a `#` comment and has no path or no text raises `moxi_secrets.AllowlistError`
    naming `where` and the line number."""
    from moxi_secrets import AllowlistError

    if text is None:
        return frozenset()
    if isinstance(text, bytes):
        try:
            text = text.decode("utf-8")
        except UnicodeDecodeError:
            raise AllowlistError(f"{where}: is not UTF-8") from None
    pairs = set()
    for n, line in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
        if not line.strip() or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) < 2 or not fields[0] or not fields[1]:
            raise AllowlistError(f"{where}: line {n}: is not path, tab, exact text, tab, "
                                 "why")
        pairs.add((fields[0], fields[1]))
    return frozenset(pairs)


def read_objects(git, specs) -> dict[str, tuple[str, bytes] | None]:
    """Each object `spec` (an object id, `:path` for the index, `<tree>:path`) read with
    one `cat-file --batch`, as git stores it: (its type, its bytes), or None for one that
    doesn't exist. `git(*args, stdin_data=)` runs git and returns its finished process
    with bytes on stdout."""
    specs = list(specs)
    if not specs:
        return {}
    done = git("cat-file", "--batch", stdin_data="".join(f"{s}\n" for s in specs))
    if done.returncode != 0:
        raise ScanError(f"git cat-file failed: {_first_line(done.stderr)}")
    out: dict[str, tuple[str, bytes] | None] = {}
    data, at = done.stdout, 0
    for spec in specs:
        end = data.index(b"\n", at)
        header = data[at:end].split(b" ")
        at = end + 1
        if header[-1] == b"missing" or len(header) != 3:
            out[spec] = None
            continue
        size = int(header[2])
        out[spec] = (header[1].decode("ascii"), data[at:at + size])
        at += size + 1
    return out


def read_blobs(git, specs) -> dict[str, bytes | None]:
    """`read_objects` for files: each spec's bytes, None for one that doesn't exist.
    Raises `ScanError` for an object that is not a file."""
    out: dict[str, bytes | None] = {}
    for spec, found in read_objects(git, specs).items():
        if found is not None and found[0] != "blob":
            raise ScanError(f"{spec} is not a file")
        out[spec] = None if found is None else found[1]
    return out


def allowlists(blobs: dict[str, bytes | None], public_spec: str, residue_spec: str,
               private: str | None):
    """(secrets' allowlist, the residue pairs) from the blobs read at those specs and the
    private file at `private` (None: no private file), which lies in the repo's common git
    dir: that directory is a place git never tracks, whatever it is named. Raises
    `AllowlistError`."""
    import os

    from moxi_secrets import Allowlist

    git_dir = None if private is None else os.path.dirname(private)
    allow = Allowlist.from_text(blobs.get(public_spec), private, public_name=public_spec,
                                git_dir=git_dir)
    return allow, residue_allowed(blobs.get(residue_spec), residue_spec)


# -- judging --------------------------------------------------------------------------------

def _shown(line: str) -> str:
    return line if len(line) <= SHOWN_CHARS else line[:SHOWN_CHARS - 3] + "..."


def _masked(text: str, hits) -> str:
    """`text` with each secrets hit's span replaced by its rule's name in brackets; hits
    that overlap share one bracket."""
    spans: list[tuple[int, int, list[str]]] = []
    for hit in sorted(hits, key=lambda h: h.start):
        if spans and hit.start < spans[-1][1]:
            start, end, names = spans[-1]
            spans[-1] = (start, max(end, hit.end),
                         names if hit.rule in names else [*names, hit.rule])
        else:
            spans.append((hit.start, hit.end, [hit.rule]))
    for start, end, names in reversed(spans):
        text = text[:start] + f"[{'/'.join(names)}]" + text[end:]
    return text


def masked(text: str, sets=SETS) -> str:
    """`text` as a provenance refusal prints it: each hit of `sets` masked, whether or
    not an allowlist passes it, so a line shown for its pointer never shows a credential
    beside it."""
    if not sets:
        return text
    # The module, not `from moxi_secrets import scan`: secrets has a submodule of that
    # name, and the import lint reads the `from` form as reaching into it.
    import moxi_secrets

    return _masked(text, moxi_secrets.scan(text, sets))


def judge(lines, names=(), *, sets=SETS, allow=None, residue=frozenset(), rules=None
          ) -> list[str]:
    """What can't be published among `lines`, `(path, line number, text)` triples, and
    `names`, path names: one printable line per hit, in path and line order. `allow` is
    secrets' allowlist, `residue` the `.residue-allow` pairs; `rules`, the provenance rules
    that run (None: publishing's config). Raises `moxi_secrets.SetUnavailable`."""
    return [line for _, line in _judge_reasons(lines, names, sets=sets, allow=allow,
                                               residue=residue, rules=rules)]


def _secret_reason(hit, *, path_name=False) -> str:
    if hit.rule == "unscanned":
        return "unscannable"
    if path_name:
        return "path-name"
    return "private-name" if hit.set == "private-names" else "credential"


def _judge_reasons(lines, names=(), *, sets=SETS, allow=None, residue=frozenset(),
                   rules=None) -> list[tuple[str, str]]:
    """`judge`'s lines, each with the key of the piece's declared reason for its hit."""
    from moxi_publishing import rules as _rules

    names = list(names)
    enabled = _rules.enabled_rules() if rules is None else tuple(rules)
    found: list[tuple[tuple, str, str]] = []
    triples = list(lines) + [(NAME_PATH, n, name) for n, name in enumerate(names, 1)]
    if sets:
        from moxi_secrets import scan_lines

        by_name: dict[int, list] = {}
        for hit in scan_lines(triples, sets, allow=allow):
            if hit.path == NAME_PATH:
                by_name.setdefault(hit.line, []).append(hit.hit)
            else:
                found.append(((hit.path, hit.line, 0), _secret_reason(hit.hit),
                              f"{hit.path}:{hit.line}: {hit.hit.set}/{hit.hit.rule}"))
        for n, hits in by_name.items():
            shown = _masked(names[n - 1], hits)
            for hit in hits:
                found.append(((names[n - 1], 0, 0), _secret_reason(hit, path_name=True),
                              f"{shown} (path name): {hit.set}/{hit.rule}"))
    by_path: dict[str, list[tuple[int, str]]] = {}
    for path, number, text in triples:
        if path != RESIDUE_ALLOW:
            by_path.setdefault(path, []).append((number, text))
    candidates: dict[str, tuple[str, ...]] = {}
    for path, batch in by_path.items():
        # One search of the file's text per rule finds every file worth reading line by
        # line: no rule's shape needs a line's start or end, so a line's match is also a
        # match in the joined text.
        joined = "\n".join(text for _, text in batch)
        candidates[path] = tuple(rule for rule, _ in _rules.hits(joined, _rules.FILES,
                                                                  enabled))
    for path, number, text in triples:
        if not candidates.get(path):
            continue
        for rule, matched in _rules.hits(text, _rules.FILES, candidates[path], every=True):
            if (path, matched) in residue:
                continue
            if path == NAME_PATH:
                found.append(((text, 0, 1), "path-name",
                              f"{masked(text, sets)} (path name): {rule}"))
            else:
                found.append(((path, number, 1), "provenance",
                              f"{path}:{number}: {rule}: {_shown(masked(text, sets))}"))
    found.sort(key=lambda item: item[0])
    seen, out = set(), []
    for _, reason, line in found:
        if line not in seen:
            seen.add(line)
            out.append((reason, line))
    return out


# -- the piece ------------------------------------------------------------------------------

def _first_line(text) -> str:
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    return (text.strip().splitlines() or ["no reason given"])[0]


def staged(git, git_dir: str | None) -> tuple[list[tuple[str, int, str]], list[str]]:
    """What the commit being made adds: its added lines as triples and its new path
    names, read from the index against HEAD. In a merge, only what is added against
    every parent, each `MERGE_HEAD` line one more base."""
    import os

    others: list[str] = []
    merge_head = os.path.join(git_dir or "", "MERGE_HEAD")
    if git_dir and os.path.exists(merge_head):
        with open(merge_head, encoding="ascii") as fh:
            others = [line.strip() for line in fh if line.strip()]
    [batch] = added(git, index=True, bases=others, want=("lines", "paths"))
    return list(batch.lines), [name for _, name in batch.paths]


def _next_step() -> str:
    return ("Nothing was committed. Take those out and commit again; or, where one is "
            f"meant to stand, allow it: a credential in {PUBLIC_ALLOW}, a provenance text "
            f"in {RESIDUE_ALLOW} (stage the file you change), a private name in "
            f"{PRIVATE_ALLOW} in the repo's git directory.")


def pre_commit(ctx):
    """The piece."""
    import os

    from moxi_repo.api import Outcome

    from moxi_publishing.message import keeps_clean, no_flag

    if not keeps_clean(ctx):
        return no_flag(ctx, PIECE_ID, clean=True)

    def git(*args, stdin_data=None):
        return ctx.git(NO_REPLACE, *args, stdin_data=stdin_data, binary=True)

    try:
        lines, names = staged(git, ctx.git_dir)
        public, residue = f":{PUBLIC_ALLOW}", f":{RESIDUE_ALLOW}"
        blobs = read_blobs(git, (public, residue))
        allow, pairs = allowlists(blobs, public, residue,
                                  os.path.join(ctx.common_dir, PRIVATE_ALLOW))
        refused = _judge_reasons(lines, names, allow=allow, residue=pairs)
    except Exception as exc:  # noqa: BLE001 - every failure to scan refuses, named
        return Outcome.refuse(f"what this commit adds can't be scanned, so it is refused: "
                              f"{exc}", reason="unscannable")
    if refused:
        return Outcome.refuse("this repo keeps a clean history, and what this commit adds "
                              "can't be published:", *(line for _, line in refused),
                              _next_step(), reason=refused[0][0])
    return Outcome.ok()


# -- the whole tree -------------------------------------------------------------------------

def scan_tree(root: str, rev: str = "HEAD", *, ci: bool = False) -> list[str]:
    """`moxi publishing scan`: every file of the tree at `rev` in the repo at `root`, read
    as git stores it, and every path name, judged as the content piece judges added lines,
    with the allowlists of that tree. `ci` leaves out the private names and the private
    allowlist. Returns the refusal lines. Raises `ScanError`,
    `moxi_secrets.SetUnavailable` or `moxi_secrets.AllowlistError`."""
    from moxi_repo.api import git as _git

    def git(*args, stdin_data=None):
        return _git(root, NO_REPLACE, *args, stdin_data=stdin_data, binary=True)

    return tree_refusals(git, rev, ci=ci)


def tree_refusals(git, rev: str, *, ci: bool = False) -> list[str]:
    """`scan_tree`'s judgement of the tree at `rev`, through `git(*args, stdin_data=)`,
    which runs git in the repo with bytes on stdout and replacement refs off."""
    return [line for _, line in _tree_reasons(git, rev, ci=ci)]


def _tree_reasons(git, rev: str, *, ci: bool = False) -> list[tuple[str, str]]:
    """The whole tree's refusal lines, each with its reason key as in `_judge_reasons`."""
    done = git("rev-parse", "--verify", "--quiet", "--end-of-options", f"{rev}^{{tree}}")
    if done.returncode != 0:
        raise ScanError(f"{rev} names no commit or tree here")
    tree = done.stdout.decode("ascii").strip()
    done = git("ls-tree", "-r", "-z", "--full-tree", tree)
    if done.returncode != 0:
        raise ScanError(f"git ls-tree failed: {_first_line(done.stderr)}")
    entries = []
    for record in done.stdout.split(b"\0"):
        if not record:
            continue
        meta, _, path = record.partition(b"\t")
        _mode, kind, oid = meta.decode("ascii").split(" ")
        entries.append((path.decode("utf-8", "surrogateescape"), kind, oid))
    blobs = read_blobs(git, sorted({oid for _, kind, oid in entries if kind == "blob"}))
    lines = []
    for path, kind, oid in entries:
        if kind != "blob":
            continue
        text = blobs[oid].decode("utf-8", "surrogateescape")
        lines += [(path, n, line) for n, line in enumerate(text.split("\n"), 1)]
    private = None
    if not ci:
        done = git("rev-parse", "--path-format=absolute", "--git-common-dir")
        if done.returncode != 0:
            raise ScanError(f"git rev-parse failed: {_first_line(done.stderr)}")
        import os

        private = os.path.join(done.stdout.decode("utf-8", "surrogateescape").strip(),
                               PRIVATE_ALLOW)
    public, residue = f"{tree}:{PUBLIC_ALLOW}", f"{tree}:{RESIDUE_ALLOW}"
    allow, pairs = allowlists(read_blobs(git, (public, residue)), public, residue, private)
    return _judge_reasons(lines, [path for path, _, _ in entries],
                          sets=CI_SETS if ci else SETS, allow=allow, residue=pairs)


__all__ = [
    "CI_SETS",
    "CONTENT",
    "FileChange",
    "NAME_PATH",
    "NO_REPLACE",
    "PIECE_ID",
    "SETS",
    "ScanError",
    "added",
    "allowlists",
    "judge",
    "masked",
    "parse_patch",
    "pre_commit",
    "read_blobs",
    "read_objects",
    "residue_allowed",
    "scan_tree",
    "staged",
    "tree_refusals",
]
