"""The public flag of a repo, and the verbs that turn publishing on and off there.

The flag is `moxi-publishing.public = true` in the repo's own git config, beside the two
keys `enable` also writes: `moxi-publishing.github` (OWNER/REPO, for the GitHub verbs and
the tag gate) and `moxi-publishing.interpreter` (the Python the hook entries were written
with, which the doctor compares). The clean flag, `moxi-publishing.clean = true`, is a
repo's choice to keep its history publishable without being public (`clean.py`). The push
piece reads the public flag first, and the message and content pieces the clean or public
flag; a piece registered in a repo without its flag refuses. The left-out mark,
`moxi-publishing.left-out = true`, keeps `moxi projects add` from turning clean history or
push approval on in the repo, whatever its answers or `project_add.*` presets say
(`projects_link`); `moxi publishing project-add disable PATH` writes it and `project-add
enable PATH` removes it.

`enable` registers the three pieces through repo's API, each piece's settings seeded
from publishing's `defaults.*` keys and overridden by `--set`, then writes the flag. It
turns clean history on as well (`clean.Prepared`): a public repo always keeps it.
A seed is written only where the piece is first registered: enabling a repo again leaves
the settings it has, as repo does with its own seeds. Every `--set` for one key together
give that key's whole list, replacing the seed or what the repo had. A call that sets the
push piece's `standing-branch`, `main` or `protected` is refused, writing nothing, when a
`standing-branch` pattern would then be bad (`push.Standing`). `disable` removes the
push piece, then the flag, then turns clean history off where `enable` turned it on or
the repo has no clean flag (one enabled before clean history existed); a repo that kept a
clean history before it was public keeps it.
"""

from __future__ import annotations

import os
import re

FLAG = "moxi-publishing.public"
CLEAN = "moxi-publishing.clean"
GITHUB = "moxi-publishing.github"
INTERPRETER = "moxi-publishing.interpreter"
LEFT_OUT = "moxi-publishing.left-out"
MESSAGE = "publishing/message"
CONTENT = "publishing/content"
PUSH = "publishing/push"
#: The three pieces, in the order `enable` registers them.
PIECES = (MESSAGE, CONTENT, PUSH)
#: The keys of a registration in git config that are not settings.
_REGISTRATION = frozenset({"event", "target", "fail", "order", "enabled", "recorded"})
_WILDCARDS = re.compile(r"[*?\[]")
#: A tag name the release scheme could read as `<distribution>-v<version>`, whatever the
#: workspace's members are, so no future member's tag slips past the check.
_RELEASE_SHAPE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*-v[0-9]")
_HEADS = "refs/heads/"
_TAGS = "refs/tags/"


class Failure(Exception):
    """A verb that could not act. `code` is its exit code: 1 failed, 2 usage, 3 refused."""

    def __init__(self, text: str, code: int = 1):
        super().__init__(text)
        self.text = text
        self.code = code


# -- the repo ----------------------------------------------------------------------------

def _project_path(path: str | os.PathLike) -> str:
    """`path`, or the root of the project it names where repo resolves keys."""
    from moxi_repo.api import ProjectUnavailable, resolve_project

    try:
        return resolve_project(os.fspath(path))
    except ProjectUnavailable as exc:
        raise Failure(exc.text, exc.code) from None


def resolve(path: str | os.PathLike) -> str:
    """The main work tree of the repo at `path`, which may be a project key where repo
    resolves one. Raises `Failure`."""
    from moxi_repo.api import NotARepo, resolve_repo

    where = _project_path(path)
    try:
        return str(resolve_repo(where).root)
    except NotARepo as exc:
        raise Failure(f"no git work tree at {exc}", 2) from None


def work_tree(path: str | os.PathLike) -> str:
    """The top of the work tree `path` is in (a linked worktree's own), where `path` may
    be a project key where repo resolves one. Raises `Failure`."""
    where = _project_path(path)
    done = _git(where, "rev-parse", "--show-toplevel")
    if done.returncode != 0 or not done.stdout.strip():
        raise Failure(f"no git work tree at {where}", 2)
    return done.stdout.strip()


def _git(root: str, *args: str):
    from moxi_repo.api import git

    return git(root, *args)


def config_get(root: str, key: str) -> str | None:
    """The last value of `key` in the repo's git config, or None."""
    done = _git(root, "config", "--get", key)
    return done.stdout.strip() if done.returncode == 0 else None


def config_get_all(root: str, key: str) -> list[str]:
    """Every value of `key` in the repo's git config, in order; none when it is unset."""
    done = _git(root, "config", "--get-all", key)
    return done.stdout.splitlines() if done.returncode == 0 else []


def _is_true(root: str, key: str) -> bool:
    done = _git(root, "config", "--type=bool", "--get", key)
    return done.returncode == 0 and done.stdout.strip() == "true"


def is_public(root: str) -> bool:
    return _is_true(root, FLAG)


def is_clean(root: str) -> bool:
    """Whether the repo keeps clean history: the clean flag, or the public flag, since a
    public repo always does."""
    return _is_true(root, CLEAN) or is_public(root)


def is_left_out(root: str) -> bool:
    """Whether the repo is left out of `moxi projects add`'s clean history and push
    approval."""
    return _is_true(root, LEFT_OUT)


def _pieces(root: str, owner: str) -> dict[str, dict]:
    """The pieces registered in the repo whose id starts with `owner` and `/`."""
    done = _git(root, "config", "--get-regexp", r"^moxi-repo\.piece\.")
    if done.returncode not in (0, 1):
        raise Failure(f"git config can't be read in {root}: {done.stderr.strip()}")
    out: dict[str, dict] = {}
    for line in done.stdout.splitlines():
        name, _, value = line.partition(" ")
        section, _, key = name[len("moxi-repo.piece."):].rpartition(".")
        if not section.startswith(owner + "/"):
            continue
        piece = out.setdefault(section, {"enabled": True, "settings": {}})
        if key == "enabled":
            piece["enabled"] = value.strip().lower() not in ("false", "no", "off", "0")
        elif key not in _REGISTRATION:
            piece["settings"].setdefault(key, []).append(value)
    return out


def registered(root: str) -> dict[str, dict]:
    """publishing's pieces registered in the repo: id -> {"enabled": bool,
    "settings": {name: [values]}}."""
    return _pieces(root, "publishing")


def piece_settings(root: str, piece_id: str) -> dict[str, list[str]] | None:
    """The settings of any owner's piece `piece_id` in the repo, {name: [values]}, or
    None when it isn't registered there."""
    found = _pieces(root, piece_id.partition("/")[0]).get(piece_id)
    return None if found is None else found["settings"]


# -- free-ref patterns -------------------------------------------------------------------

def looks_like_release_tag(name: str) -> bool:
    """Whether tag `name` (without `refs/tags/`) has the shape of a release tag,
    `<package>-v<version>`: read loosely, so it says yes to more names than the scheme
    makes, never fewer."""
    return "/" not in name and _RELEASE_SHAPE.match(name) is not None


def free_ref_problem(pattern: str) -> str | None:
    """Why `pattern` can't be a `free-ref` value, or None. A pattern is a full ref name in
    which `*`, `?` and `[...]` are wildcards; one that could match a branch or a release
    tag is refused, since branches and release tags keep their own rules."""
    if not pattern.startswith("refs/"):
        return f"{pattern!r} is not a full ref name; it starts with refs/"
    wild = _WILDCARDS.search(pattern)
    prefix = pattern if wild is None else pattern[:wild.start()]
    if (prefix.startswith(_HEADS) if wild is None
            else prefix.startswith(_HEADS) or _HEADS.startswith(prefix)):
        return (f"{pattern!r} could match a branch (refs/heads/), and branches keep their "
                "own rules: no rewrite, deletion only once merged")
    if wild is None:
        tag = pattern[len(_TAGS):] if pattern.startswith(_TAGS) else None
        release = tag is not None and _RELEASE_SHAPE.match(tag) is not None
    elif prefix.startswith(_TAGS):
        release = "/" not in prefix[len(_TAGS):]
    else:
        release = _TAGS.startswith(prefix)
    if release:
        return (f"{pattern!r} could match a release tag (<package>-v<version>), and a "
                "release tag is never moved or deleted; name a ref outside them, such as "
                "refs/notes/* or refs/tags/docs/*")
    return None


# -- enable, disable ---------------------------------------------------------------------

def _github_from_origin(root: str) -> str | None:
    url = config_get(root, "remote.origin.url")
    if not url:
        return None
    match = re.match(r"(?:https?://(?:[^@/]+@)?github\.com/|(?:ssh://)?git@github\.com[:/])"
                     r"([A-Za-z0-9-]+/[A-Za-z0-9._-]+?)(?:\.git)?/?$", url)
    return match.group(1) if match else None


def _planned(sets) -> dict[str, list[str]]:
    """The call's `--set`s by lower-cased key, each with its whole list."""
    out: dict[str, list[str]] = {}
    for item in sets:
        key, eq, value = item.partition("=")
        if not eq or not key:
            raise Failure(f"--set {item!r}: write it KEY=VALUE (KEY= alone removes the key)",
                          2)
        out.setdefault(key.lower(), []).append(value)
    return out


def _check_sets(planned: dict[str, list[str]]) -> None:
    from moxi_publishing import push

    for value in planned.get(push.FREE_REF, []):
        if value == "":
            continue
        why = free_ref_problem(value)
        if why is not None:
            raise Failure(f"--set {push.FREE_REF}: {why}; nothing was written", 2)
    for value in planned.get(push.WORD_REQUIRED, []):
        if value != "":
            raise Failure(f"--set {push.WORD_REQUIRED}: the setting is retired, and push "
                          "approval asks for the word now (moxi publishing approval "
                          f"enable PATH --branch PATTERN); only --set {push.WORD_REQUIRED}= "
                          "to remove it is taken; nothing was written", 2)


def _check_standing(planned: dict[str, list[str]], current: dict[str, list[str]]) -> None:
    """Refuse a call that would leave a bad `standing-branch` pattern: each must be a fixed
    prefix ending in `/` then `*`, matching neither `main` nor a `protected` branch, read
    as they will stand after the call (`current` is the push piece's settings now, or its
    seeds where it isn't registered yet). Judged only when the call sets one of the three
    keys, so a call that touches none of them never fails on a value already there."""
    from moxi_publishing import push

    keys = (push.STANDING_BRANCH, push.MAIN, push.PROTECTED)
    if not any(key in planned for key in keys):
        return
    after = {key: planned[key] if key in planned else current.get(key, []) for key in keys}
    for problem in push.Standing(after).problems:
        raise Failure(f"--set {push.STANDING_BRANCH}: {problem}; nothing was written", 2)


def _seeds() -> dict[str, dict[str, list[str]]]:
    """The settings each piece starts with where it is first registered."""
    from moxi import config

    from moxi_publishing import message, push, settings

    try:
        values = settings.load()
    except config.ConfigError as exc:
        raise Failure(f"publishing's config can't be read: {exc}") from None
    return {MESSAGE: {message.DROP_TRAILER: [str(k) for k in values[settings.DROP_TRAILERS]]},
            PUSH: {push.MAIN: [str(values[settings.MAIN])]}}


def _names_empty() -> str | None:
    """A warning when secrets' private names list is empty or can't be read, else None."""
    from moxi_secrets import SetUnavailable, private_names

    try:
        names = private_names()
    except SetUnavailable as exc:
        return f"warning: {exc}; the pieces refuse every commit until it loads"
    if not (names.words or names.anywhere or names.emails):
        return ("warning: secrets' private names list is empty, so no private name is "
                "refused; add yours with: moxi config secrets")
    return None


def enable(path: str | os.PathLike, *, github: str | None = None,
           sets: list[str] | tuple = ()) -> list[str]:
    """Mark the repo at `path` public, register the three pieces and turn clean history
    on. Returns the lines to print. Raises `Failure`; a refused `--set` writes nothing.

    repo registers the pieces first, judging every `--set` before it writes, and the flag
    is written after: a run that stops between them leaves pieces that refuse every commit
    until the flag is there, never a flag with nothing guarding it."""
    from moxi_repo import api

    from moxi_publishing import clean

    root = resolve(path)
    planned = _planned(sets)
    _check_sets(planned)
    if github is not None and not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", github):
        raise Failure(f"--github {github!r}: write it OWNER/REPO; nothing was written", 2)
    seeds = _seeds()
    have = registered(root)
    _check_standing(planned, have[PUSH]["settings"] if PUSH in have else seeds[PUSH])
    given = list(sets)
    for piece in PIECES:
        if piece in have:
            continue
        for key, values in seeds.get(piece, {}).items():
            if key not in planned:
                given += [f"{key}={value}" for value in values]
    known = config_get(root, GITHUB)
    github = github or (None if known else _github_from_origin(root))
    prepared = clean.Prepared(root)
    clean_before = _is_true(root, CLEAN)
    try:
        report = api.add(root, *PIECES, *prepared.named, sets=given + prepared.sets)
    except api.Failure as exc:
        raise Failure(exc.text, exc.code) from None
    prepared.remember(root)
    if not clean_before:
        done = _git(root, "config", clean.CLEAN_WITH_PUBLIC, "true")
        if done.returncode != 0:
            raise Failure(f"git config {clean.CLEAN_WITH_PUBLIC} failed in {root}: "
                          f"{done.stderr.strip()}")
    for key, value in ((CLEAN, "true"), (FLAG, "true"), (INTERPRETER, api.interpreter()),
                       *(((GITHUB, github),) if github else ())):
        done = _git(root, "config", key, value)
        if done.returncode != 0:
            raise Failure(f"git config {key} failed in {root}: {done.stderr.strip()}; the "
                          "pieces are registered and refuse every commit until moxi "
                          f"publishing enable {root} runs again")
    lines = [f"marked {root} public ({FLAG}); it keeps a clean history ({CLEAN})",
             *report.lines, *report.problems, *prepared.lines()]
    if not (github or known):
        lines.append(f"note: no GitHub repo is known; name it with: moxi publishing enable "
                     f"{root} --github OWNER/REPO")
    warning = _names_empty()
    if warning:
        lines.append(warning)
    return lines


def disable(path: str | os.PathLike) -> list[str]:
    """Remove the push piece from the repo at `path`, then the flag, then clean history
    where `enable` turned it on or no clean flag is set. Returns the lines to print.
    Raises `Failure`."""
    from moxi_repo import api
    from moxi_repo.api import quote_arg

    from moxi_publishing import clean

    root = resolve(path)
    lines = []
    clean_off = (config_get(root, clean.CLEAN_WITH_PUBLIC) == "true"
                 or not _is_true(root, CLEAN))
    present = [piece for piece in (PUSH,) if piece in registered(root)]
    if present:
        try:
            report = api.remove(root, *present)
        except api.Failure as exc:
            raise Failure(exc.text, exc.code) from None
        lines += report.lines + report.problems
    done = _git(root, "config", "--unset-all", FLAG)
    if done.returncode not in (0, 5):
        raise Failure(f"git config --unset-all {FLAG} failed in {root}: "
                      f"{done.stderr.strip()}")
    lines.append(f"{root} is no longer marked public")
    if clean_off:
        lines += clean.disable(root)
    else:
        lines.append(f"{root} still keeps the clean history it kept before it was public; "
                     "turn that off with: moxi publishing clean-history disable "
                     f"{quote_arg(root)}")
    return lines


# -- the listing -------------------------------------------------------------------------

def listing() -> list[dict]:
    """Every repo repo has indexed that keeps a clean history, has push approval, is
    marked public or is left out of project add: {"root", "github", "interpreter",
    "public", "clean", "approval" (its branch patterns, or None without the piece),
    "left_out", "full_scan_owed", "pieces": {id: {"enabled", "settings"} or None when
    missing}}, sorted by root. `full_scan_owed` is `push.scan_owed` for a public repo
    (None when it can't be told) and False for any other. `pieces` holds the pieces the repo's choices
    want (the three for a public repo, message and content for a clean one) and the
    approval piece where it is registered. A repo that can't be opened is left out."""
    from moxi_repo import api

    from moxi_publishing import approval, clean, push

    try:
        repos = api.indexed_repos()
    except api.Failure as exc:
        raise Failure(exc.text, exc.code) from None
    out = []
    for _key, _entry, repo, _why in repos:
        if repo is None:
            continue
        root = str(repo.root)
        public, kept = is_public(root), is_clean(root)
        have = registered(root)
        approved = have.get(approval.PIECE_ID)
        left_out = is_left_out(root)
        if not (public or kept or approved or left_out):
            continue
        wanted = PIECES if public else clean.PIECES if kept else ()
        if approved:
            wanted = (*wanted, approval.PIECE_ID)
        out.append({"root": root, "github": config_get(root, GITHUB),
                    "interpreter": config_get(root, INTERPRETER), "public": public,
                    "clean": kept,
                    "approval": (approval.patterns_of(approved["settings"]) if approved
                                 else None),
                    "left_out": left_out,
                    "full_scan_owed": push.scan_owed(root) if public else False,
                    "pieces": {piece: have.get(piece) for piece in wanted}})
    return sorted(out, key=lambda item: item["root"])


__all__ = ["FLAG", "CLEAN", "GITHUB", "INTERPRETER", "LEFT_OUT", "PIECES", "Failure",
           "config_get", "config_get_all", "disable", "enable", "free_ref_problem",
           "is_clean", "is_left_out", "is_public", "listing", "looks_like_release_tag",
           "piece_settings", "registered", "resolve", "work_tree"]
