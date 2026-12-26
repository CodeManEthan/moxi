"""The push piece, `publishing/push`: what a push makes public.

It runs on pre-push, fail closed, order 50. Its settings, in each repo's git config:

- `main`, one value: the repo's main branch;
- `protected`, any number: branches beside `main` a push may never delete;
- `word-required`, retired: the word is the approval piece's now. While it holds `true`
  every push is refused, naming the commands that move it (`approval enable`) and remove
  it (`enable --set word-required=`), so no repo loses its approval silently;
- `free-ref`, any number: ref patterns outside branches and release tags that a push may
  create, move or delete. A pattern never applies to a branch (`refs/heads/*`) or to a
  release tag, and `moxi publishing enable` refuses one that could match either;
- `standing-branch`, any number: patterns such as `ci/*` naming standing branches (see
  STANDING BRANCHES below).

Nothing leaves unless every ref the push moves follows these rules:

- a branch is created, or moved forward: the remote's tip is an ancestor of the new one;
- a branch is deleted only when it is not `main` or protected, and the remote's tip, read
  locally, is an ancestor of the tracking ref of `main`; a tip not here, or no tracking
  ref, refuses with "fetch first" (for a push to a bare URL, which no fetch gives tracking
  refs, with "push through a named remote");
- a tag shaped like a release tag is never moved or deleted; one created must be a release
  tag of a member at its commit and pass the tag gate (`moxi_publishing.tags.gate`), read
  against `<remote>/<main>`;
- any other ref, another tag among them, moves only when a `free-ref` pattern names it;
- every ref pushed points at a commit, or at a tag whose chain ends at one;
- a push creates at most one tag, of any kind, so each tag gets its own push event and
  its own release run, and no release waits on another tag of the same push. (GitHub
  starts nothing at all for the tags of a push that creates more than three.)

And everything the push makes public for the first time passes what a commit would have
had to pass. Already public means reachable from a branch or tag that the address the push
goes to lists, asked at each push, or from a ref line's remote tip (repo's
`moxi_repo.api.outgoing`, given the address git hands the hook). An address that doesn't
answer refuses the push, naming the address and git's reason and no commit or file, unless
every ref pushed moves on from a tip this repo holds; then a refusal for a commit sent says
that the address didn't answer. The commits are judged 200 at a time (`in_parts`), which
says on stderr how far it is for a push of more than 200. For each commit sent, as repo's
shared reader (`moxi_repo.api.read_added`) gives it: its added lines and new path names, read as the content piece reads them (a
merge by its own lines only), with the allowlists that commit holds; its message, through the message piece's sets and rules and the repo's
`repo/commit-rules` rules; its headers whole (author, committer, a merged signed tag),
through secrets' sets at `@author`. A trailer still there whose key is on `drop-trailer`
or `pass-trailer` means a commit-msg hook didn't run; it refuses a commit whose committer
is the repo's own identity (secrets' `author.*`), and a foreign commit is scanned like
any other. For each tag pushed, each tag object of its chain: its headers and message the
same way. Each ref name goes through secrets' sets at `@ref`.

WHOLE TREES. A file already public is not read again by that scan, so a name added to
secrets' private-names list later would stay in it unseen. Once everything above passes,
the piece compares secrets' `names_fingerprint()` with each branch's record in the repo's
git config (`names_scanned_key(branch)`), the fingerprint the last passing whole-tree
scan of that branch used. Each branch the push creates or moves whose record differs, or
has none, has the whole tree at its new tip scanned (`content.tree_refusals`, private
names and all); a push that only deletes, or only pushes tags, scans none. The record is
per branch because the scan reads only the branches pushed: a later push of another
branch still owes its own. A hit refuses the push, naming each hit and the ways on, and
records nothing, so the next push scans again. When every tree passes, the push is
logged and the fingerprint written to each scanned branch's record; a branch the push
deletes has its record dropped. A record holds no name.

In a repo that sets `standing-branch`, a push to the publishing remote (the URL reduces
by `github_repo` to the OWNER/REPO in `moxi-publishing.github`) that creates or moves
`main` to commit C passes only when GitHub has, at C, a run of the root `pyproject.toml`'s
`check-workflow` (read at C) from a push to a standing branch, in whose jobs `check-job`
(read at C) concluded `success` (`main_ci`). GitHub is read as the tag gate reads it
(`tags.default_web`), each read bounded at ten seconds, and the jobs are GitHub's latest
attempt of the run (the jobs list's default), so a re-run that passed counts and one that
failed after a pass does not. A read that fails or a setting missing at C refuses, naming
which. This adds to the rule that `main` only moves forward. A push of
`main` from a repo with no `standing-branch`, or to any other URL, reads no CI here.

STANDING BRANCHES. A `standing-branch` value is a fixed prefix of one or more path parts,
each ending in `/`, then `*` (`ci/*`), and must not match `main` or a `protected` branch;
while any value breaks that, every push is refused (`Standing`). A branch under a pattern
(`refs/heads/ci/x`) is a standing branch:

- it is created, moved or forced only to a commit (not a tag object) that is the tip of
  the local branch named by the rest of its name (`ci/x` at the tip of local `x`), so
  nothing but a local branch's tip goes out under the prefix;
- it is deleted whatever its tip, with no merge check and no fetch first;
- what it sends is judged as any push's, with no setting that narrows it;
- its entry in the log's `refs` names the pattern that allowed it (`standing`).

Another pre-push guard that reads this setting must reduce URLs by `github_repo` and judge
patterns by `Standing` exactly, or the two disagree on one push.

A push that passes is logged first: one JSON line in the module's state directory,
`pushes.jsonl`. A log that can't be written refuses the push. Its `word` is
`MOXI_PUBLISHING_PUSH_WORD` as the push carried it, or null when none, or a blank one, was
given; the approval piece judges it.

Each refusal names the key of one of the piece's declared reasons, the first reason's
when there are several, for the git hooks' history, and hands over no file and no line:
a reason may carry git's own words, an address or a branch. Each reason is added with its
key (`_Reader.add`); `reasons` stays the lines that print.

Standard library only at import.
"""

from __future__ import annotations

import os
import re

#: The piece's declaration, read through the entry point `publishing.push`.
PUSH = {
    "event": "pre-push",
    "target": "moxi_publishing.push:pre_push",
    "fail": "closed",
    "order": 50,
    "doc": "In a public repo, refuse a push that rewrites or deletes what it may not, or "
           "makes public what a commit would have refused.",
    "settings": {"main": "one", "protected": "multi", "word-required": "one",
                 "free-ref": "multi", "standing-branch": "multi"},
    "reasons": {
        "content": "a pushed commit adds what a commit would have refused",
        "deleted": "the push would delete a branch that may not be deleted",
        "fetch-first": "the remote's tip isn't here, so the push can't be judged",
        "free-ref": "the push moves a ref outside branches that free-ref doesn't name",
        "header": "a pushed commit's or tag's header holds a credential or a private name",
        "log": "the push log can't be written",
        "main-ci": "main moves only to a commit whose check passed on a standing branch",
        "message": "a pushed commit's or tag's message can't be published",
        "no-answer": "the push address did not answer when asked what it has",
        "no-flag": "the repo isn't marked public",
        "not-a-commit": "a pushed ref would point at something other than a commit",
        "ref-name": "a pushed ref's name holds a credential or a private name",
        "release-tag": "a release tag would be moved, deleted, or created without passing "
                       "the tag gate",
        "repo-too-old": "the moxi-repo here is too old for the push piece",
        "rewrite": "the push would rewrite a public branch",
        "standing-branch": "a standing branch goes out only at the tip of its local branch",
        "standing-setting": "the standing-branch setting holds a value that is not a good "
                            "pattern",
        "tags": "the push creates more than one tag",
        "trailer": "a pushed commit still has a trailer a commit-msg hook removes",
        "unchecked": "the push could not be checked",
        "whole-tree": "a branch's whole tree holds what the private names now refuse",
        "word-required": "the retired word-required setting still holds true",
    },
}

PIECE_ID = "publishing/push"
MAIN = "main"
PROTECTED = "protected"
WORD_REQUIRED = "word-required"
FREE_REF = "free-ref"
STANDING_BRANCH = "standing-branch"
#: The repo's OWNER/REPO on GitHub, in its git config: where a push of `main` waits for
#: `main_ci`, which reads CI there.
GITHUB_KEY = "moxi-publishing.github"
#: Where the push names the place it was approved; the approval piece reads it, and the
#: log keeps it.
WORD_ENV = "MOXI_PUBLISHING_PUSH_WORD"
#: The most tags one push may create: one, of any kind.
MAX_TAGS = 1
#: The push log's file name in the module's state directory.
LOG_FILE = "pushes.jsonl"
#: The paths secrets scans a commit's headers and a ref's name at.
AUTHOR_PATH = "@author"
REF_PATH = "@ref"
#: The last part of a branch's record in the repo's git config: the fingerprint of
#: secrets' private names that the branch's last passing whole-tree scan at a push used
#: (see WHOLE TREES and `names_scanned_key`).
NAMES_SCANNED = "names-scanned"
#: The git config section the records sit in.
_RECORDS = "moxi-publishing"
_HEADS = "refs/heads/"
_TAGS = "refs/tags/"


#: A good `standing-branch` value: a fixed prefix of one or more path parts, each ending
#: in `/`, then `*`.
_STANDING = re.compile(r"^((?:[^/*?\[\\\s]+/)+)\*$")
#: The OWNER/REPO a GitHub URL names, in the three forms git sends to GitHub only:
#: `git@github.com:O/R`, `ssh://git@github.com[:port]/O/R` and
#: `https://[user@]github.com/O/R`, each with one `.git` optional. USER is one or more
#: ASCII letters, digits, `.`, `_` and `-`, and any other byte refuses the URL: some,
#: such as `#`, `?`, `\` or a control character, end the URL's authority in git and move
#: the real host. Matched against the whole string (`github_repo`).
#: The bytes an https USER may hold.
_USER = r"[A-Za-z0-9._-]+"
_GITHUB_REPO = re.compile(r"(?:git@github\.com:|ssh://git@github\.com(?::[0-9]+)?/"
                          r"|https://(?:" + _USER + r"@)?github\.com/)"
                          r"([A-Za-z0-9-]+/[A-Za-z0-9._-]+?)(?:\.git)?")


def github_repo(url: str) -> str | None:
    """The OWNER/REPO `url` reduces to, or None. Only the whole of `url` in one of the
    three forms git sends to GitHub reduces (`_GITHUB_REPO`, by `fullmatch`, so no
    trailing newline or `/`); anything else, such as `git@github.com/O/R` (no colon: git
    takes it for a local directory), `http://`, `ssh://git@github.com:O/R`, another host,
    or an https USER with any byte but ASCII letters, digits, `.`, `_` and `-` (git sends
    `https://evil.example#@github.com/O/R` to evil.example), reduces to nothing."""
    match = _GITHUB_REPO.fullmatch(url)
    return match.group(1) if match else None


def _under(branch: str, prefix: str) -> bool:
    return branch.startswith(prefix) and len(branch) > len(prefix)


def standing_problem(value: str, main: str, protected) -> str | None:
    """Why `value` can't be a `standing-branch` pattern, or None: it must be a fixed
    prefix ending in `/` then `*`, and match neither `main` nor a `protected` branch."""
    match = _STANDING.match(value)
    if match is None:
        return (f"{STANDING_BRANCH} {value!r} is not a fixed prefix ending in / followed "
                "by *, such as ci/*")
    hit = [b for b in [main, *sorted(protected)] if _under(b, match.group(1))]
    if hit:
        return f"{STANDING_BRANCH} {value!r} matches {hit[0]}, which is main or protected"
    return None


class Standing:
    """A repo's standing branches, from the push piece's settings: `patterns`, the good
    `standing-branch` values, and `problems`, one line per value that is not a good
    pattern. Blank values are skipped and repeats read once."""

    def __init__(self, settings: dict):
        main = _one(settings, MAIN) or "main"
        protected = {v.strip() for v in settings.get(PROTECTED, ()) if v.strip()}
        values = [v.strip() for v in settings.get(STANDING_BRANCH, ()) if v.strip()]
        self.patterns: list[str] = []
        self.problems: list[str] = []
        for value in dict.fromkeys(values):
            why = standing_problem(value, main, protected)
            if why is None:
                self.patterns.append(value)
            else:
                self.problems.append(why)

    def match(self, remote_ref: str) -> str | None:
        """The pattern that makes `remote_ref` a standing branch, or None. Only a branch
        under a pattern's prefix with something after it matches; a tag never does."""
        if not remote_ref.startswith(_HEADS):
            return None
        branch = remote_ref[len(_HEADS):]
        return next((p for p in self.patterns if _under(branch, p[:-1])), None)


def _zero(sha: str) -> bool:
    return not sha.strip("0")


def names_scanned_key(branch: str) -> str:
    """The git config key of `branch`'s whole-tree scan record, `branch` being the name
    on the remote without `refs/heads/`: `moxi-publishing.<branch>.names-scanned`. git
    reads everything between the first and the last dot as the subsection, so a branch
    name with dots or slashes is kept whole."""
    return f"{_RECORDS}.{branch}.{NAMES_SCANNED}"


def _one(settings: dict, key: str) -> str | None:
    values = [v for v in settings.get(key, ()) if v.strip()]
    return values[-1].strip() if values else None


def _true(value: str | None) -> bool:
    return (value or "").strip().lower() in ("true", "yes", "on", "1")


def _free(ref: str, patterns) -> bool:
    """Whether a `free-ref` pattern names `ref`. Never a branch or a release tag."""
    from fnmatch import fnmatchcase

    from moxi_publishing.flag import looks_like_release_tag

    if ref.startswith(_HEADS):
        return False
    if ref.startswith(_TAGS) and looks_like_release_tag(ref[len(_TAGS):]):
        return False
    return any(fnmatchcase(ref, pattern) for pattern in patterns)


# -- reading objects ------------------------------------------------------------------------

def _headers(raw: bytes) -> tuple[list[tuple[str, str]], str]:
    """A commit's or tag's headers as (name, value, continuation lines joined by
    newlines), and its message."""
    text = raw.decode("utf-8", "surrogateescape")
    head, _, message = text.partition("\n\n")
    headers: list[tuple[str, str]] = []
    for line in head.split("\n"):
        if line.startswith(" ") and headers:
            name, value = headers[-1]
            headers[-1] = (name, value + "\n" + line[1:])
        elif line:
            name, _, value = line.partition(" ")
            headers.append((name, value))
    return headers, message


def _identity(value: str) -> tuple[str, str]:
    """(name, email) of an author, committer or tagger header's value."""
    name, _, rest = value.partition(" <")
    return name.strip(), rest.partition(">")[0].strip()


class _Reader:
    """Judges commit and tag objects' headers and messages, adding to `reasons`, the lines
    that print, and to `keys`, the key of the declared reason of each."""

    def __init__(self, sets=None):
        from moxi_publishing.content import SETS

        self.sets = SETS if sets is None else tuple(sets)
        self.reasons: list[str] = []
        self.keys: list[str] = []

    def add(self, key: str, lines) -> None:
        """Add the printed `lines` of one reason, each under the key `key`."""
        lines = list(lines)
        self.reasons += lines
        self.keys += [key] * len(lines)

    def judge_headers(self, where: str, headers, skip) -> None:
        """Every header but those in `skip`, through secrets' sets at `@author`; a merged
        signed tag's text also as a tag."""
        from moxi_secrets import scan_lines

        lines, n = [], 0
        for name, value in headers:
            if name in skip:
                continue
            if name == "mergetag":
                self.judge_tag(f"{where} mergetag", value.encode("utf-8", "surrogateescape"))
                continue
            for part in value.split("\n"):
                n += 1
                lines.append((AUTHOR_PATH, n, f"{name} {part}"))
        for hit in scan_lines(lines, self.sets):
            name = lines[hit.line - 1][2].partition(" ")[0]
            self.add("unchecked" if hit.hit.rule == "unscanned" else "header",
                     [f"{where} {name} header: {hit.hit.set}/{hit.hit.rule}"])

    def add_message(self, where: str, judged) -> None:
        """Add the refusals of a judged commit or tag message in printed order."""
        for (_, line), key in zip(judged.refusals, judged.reasons, strict=True):
            self.add("unchecked" if key == "unchecked" else "message",
                     [f"{where} message {line}"])

    def judge_tag(self, where: str, data: bytes) -> None:
        from moxi_publishing import message

        headers, text = _headers(data)
        self.judge_headers(where, headers, skip=("object", "type"))
        judged = message.judge(text, sets=self.sets, whole=True)
        self.add_message(where, judged)


def judge_history(git, rev: str, from_rev: str | None, *, sets=None) -> list[str]:
    """The refusals for what `rev` brings beyond `from_rev`: each commit of `from_rev..rev`, its
    headers whole and its message, and, when `rev` names an annotated tag, each tag object
    of its chain. `git(*args, stdin_data=)` runs git with bytes on stdout. Raises
    `content.ScanError`."""
    from moxi_publishing import message
    from moxi_publishing.content import ScanError, added, read_objects

    reader = _Reader(sets)
    obj = rev
    seen = set()
    while True:
        found = read_objects(git, [obj])[obj]
        if found is None:
            raise ScanError(f"{obj} names no object here")
        if found[0] != "tag" or obj in seen:
            break
        seen.add(obj)
        reader.judge_tag(f"tag {rev}", found[1])
        obj = dict(_headers(found[1])[0]).get("object", "").strip()
    if from_rev is None:
        return reader.reasons
    for batch in added(git, revisions=(f"{from_rev}..{rev}", "--"),
                       want=("headers", "message")):
        short = batch.commit[:12]
        reader.judge_headers(short, batch.headers, skip=("tree", "parent"))
        judged = message.judge(batch.message, sets=reader.sets, whole=True)
        reader.add_message(short, judged)
    return reader.reasons


def given_word() -> str | None:
    """The push word in this process's environment, `WORD_ENV`; a blank one is none."""
    word = os.environ.get(WORD_ENV) or None
    return None if word is None or not word.strip() else word


class _Push(_Reader):
    """One push being judged: the context, its settings, and what it found."""

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        settings = ctx.settings
        self.main = _one(settings, MAIN) or "main"
        self.protected = {v.strip() for v in settings.get(PROTECTED, ()) if v.strip()}
        self.word_required = _true(_one(settings, WORD_REQUIRED))  # retired; refused
        self.free = [v.strip() for v in settings.get(FREE_REF, ()) if v.strip()]
        self.remote = ctx.args[0] if ctx.args else ""
        self.url = ctx.args[1] if len(ctx.args) > 1 else self.remote
        from moxi_repo.api import shown_url

        # What is printed and logged; a push to a bare URL gives git the URL as the remote.
        self.shown_remote, self.shown_url = shown_url(self.remote), shown_url(self.url)
        self.updates = ctx.updates
        self.word = given_word()
        self.standing = Standing(settings)
        self.commits: list[str] = []
        #: Why the address gave no answer when the push went on without one, else None.
        self.unanswered: str | None = None
        #: The fingerprint and the branches to record it for once the push passes: set
        #: when whole trees were scanned and every one passed.
        self.names_scanned: tuple[str, list[str]] | None = None

    def redacted(self, text: str) -> str:
        """`text` as it may be printed or logged: without the push URL's userinfo."""
        from moxi_repo.api import redacted

        return redacted(text, (self.remote, self.url))

    def fetch_fix(self) -> str:
        """How to bring the remote's refs here. git passes a push to a bare URL the URL as
        the remote too, and no fetch makes tracking refs under a URL, so the fix there is a
        named remote."""
        if self.remote == self.url:
            return (f"push through a named remote instead (git remote add NAME "
                    f"{self.shown_url}, git fetch NAME, then git push NAME ...), since no "
                    "fetch makes tracking refs for a bare URL")
        return f"fetch first (git fetch {self.shown_remote})"

    def git(self, *args, stdin_data=None, timeout_s=None):
        from moxi_publishing.content import NO_REPLACE

        return self.ctx.git(NO_REPLACE, *args, stdin_data=stdin_data, timeout_s=timeout_s,
                            binary=True)

    def checked(self, *args, stdin_data=None, timeout_s=None) -> bytes:
        from moxi_publishing.content import ScanError, _first_line

        done = self.git(*args, stdin_data=stdin_data, timeout_s=timeout_s)
        if done.returncode != 0:
            raise ScanError(f"git {args[0]} failed: {_first_line(done.stderr)}")
        return done.stdout

    # -- the publishing remote ---------------------------------------------------------

    def github(self) -> str | None:
        """`GITHUB_KEY`'s value, or None when it is unset or blank; read once."""
        if not hasattr(self, "_github"):
            done = self.git("config", "--get", GITHUB_KEY)
            value = done.stdout.decode("utf-8", "surrogateescape").strip()
            self._github = value if done.returncode == 0 and value else None
        return self._github

    def to_publishing(self) -> bool:
        """Whether the repo sets a standing pattern and the push goes to the publishing
        remote: the URL reduces to `GITHUB_KEY`'s value."""
        github = self.github() if self.standing.patterns else None
        return bool(github and github_repo(self.url) == github)

    def judge_leftover(self) -> None:
        """Refuse every push while the retired `word-required` holds true."""
        if not self.word_required:
            return
        from moxi_repo.api import quote_arg

        root = quote_arg(self.ctx.root or ".")
        self.add("word-required", [
            f"this repo's push piece still holds {WORD_REQUIRED} = true, which is retired: "
            "the word is push approval's now, so no push goes out until it moves there",
            f"turn approval on with moxi publishing approval enable {root} --branch PATTERN "
            f"(a pattern per branch to guard; '*' is every branch), then remove the "
            f"setting with moxi publishing enable {root} --set {WORD_REQUIRED}="])

    # -- each ref line --------------------------------------------------------------------

    def chains(self) -> dict[str, list[tuple[str, bytes]]]:
        """For each local sha pushed: the objects from it down to the first one that is
        not a tag, each as (type, bytes); the last is what the ref finally names, or
        ("missing", b"") when the chain can't be followed."""
        from moxi_publishing.content import read_objects

        starts = sorted({u.local_sha for u in self.updates if not _zero(u.local_sha)})
        found = read_objects(self.git, starts)
        out: dict[str, list[tuple[str, bytes]]] = {}
        for start in starts:
            chain: list[tuple[str, bytes]] = []
            obj, seen = found.get(start), {start}
            while obj is not None and obj[0] == "tag":
                chain.append(obj)
                target = dict(_headers(obj[1])[0]).get("object", "").strip()
                if not target or target in seen:
                    obj = None
                    break
                seen.add(target)
                if target not in found:
                    found.update(read_objects(self.git, [target]))
                obj = found.get(target)
            chain.append(obj if obj is not None else ("missing", b""))
            out[start] = chain
        return out

    def present(self, shas) -> set[str]:
        from moxi_publishing.content import read_objects

        shas = [s for s in set(shas) if not _zero(s)]
        found = read_objects(self.git, shas)
        return {s for s, obj in found.items() if obj is not None}

    def is_ancestor(self, older: str, newer: str) -> bool:
        done = self.git("merge-base", "--is-ancestor", older, newer)
        if done.returncode not in (0, 1):
            from moxi_publishing.content import ScanError, _first_line

            raise ScanError(f"git merge-base failed: {_first_line(done.stderr)}")
        return done.returncode == 0

    def tracking(self, branch: str) -> str | None:
        done = self.git("rev-parse", "--verify", "--quiet", "--end-of-options",
                        f"refs/remotes/{self.remote}/{branch}^{{commit}}")
        return done.stdout.decode("ascii").strip() if done.returncode == 0 else None

    def judge_refs(self, chains) -> None:
        from moxi_publishing.flag import looks_like_release_tag

        here = self.present([u.remote_sha for u in self.updates])
        created_tags = 0
        for u in self.updates:
            ref, deleting, creating = u.remote_ref, _zero(u.local_sha), _zero(u.remote_sha)
            if not deleting:
                end = chains[u.local_sha][-1][0]
                if end != "commit":
                    self.add("not-a-commit", [f"{ref}: it would point at a {end}, not a "
                                              "commit or a tag of one; a public repo "
                                              "pushes no other object"])
                    continue
            if ref.startswith(_HEADS):
                pattern = self.standing.match(ref)
                if pattern:
                    self.judge_standing(u, pattern, chains, deleting=deleting)
                else:
                    self.judge_branch(u, ref[len(_HEADS):], deleting=deleting,
                                      creating=creating, here=here)
                continue
            if ref.startswith(_TAGS):
                if creating and not deleting:
                    created_tags += 1
                if looks_like_release_tag(ref[len(_TAGS):]):
                    if creating and not deleting:
                        self.judge_release_tag(u.local_sha, ref[len(_TAGS):])
                    else:
                        self.add("release-tag", [f"{ref}: a release tag is never moved "
                                                 "or deleted"])
                    continue
            if not _free(ref, self.free):
                what = "deleted" if deleting else "created" if creating else "moved"
                self.add("free-ref", [
                    f"{ref}: a ref outside branches may be {what} only when the push "
                    f"piece's {FREE_REF} setting names it"])
        if created_tags > MAX_TAGS:
            self.add("tags", [f"the push creates {created_tags} tags; a push creates at "
                              "most one tag, so each gets its own push event and release "
                              "run: push them one at a time"])

    def judge_release_tag(self, local_sha: str, name: str) -> None:
        """A tag shaped like a release tag, created: the tag gate when the scheme reads it
        as one at its commit; refused when it doesn't, since the shape keeps it from
        `free-ref`."""
        from moxi_publishing import flag, tags

        commit, why = tags.peel(self.git, local_sha)
        parsed = None
        if commit is not None:
            try:
                parsed = tags.parse_tag(name, tags.workspace(self.git, commit).members)
            except tags.ReleaseError as exc:
                why = f"the workspace at {commit[:12]} can't be read: {exc}"
        if parsed is None:
            why = why or "it names no member and version at its commit"
            self.add("release-tag", [f"{_TAGS}{name}: shaped like a release tag, but "
                                     f"{why}; a release tag names a member and its "
                                     "version"])
            return
        where = tags.Where(f"refs/remotes/{self.remote}/{self.main}", self.main,
                           flag.config_get(self.ctx.root, "moxi-publishing.github"))
        verdict = tags.gate(self.git, name, where=where, tag_object=local_sha)
        self.add("release-tag", [f"{_TAGS}{name}: {line}" for line in verdict.refusals()])

    def judge_standing(self, u, pattern: str, chains, *, deleting: bool) -> None:
        """A standing branch: deleted freely; created, moved or forced only to a commit
        that is the tip of the local branch named by the rest of its name."""
        if deleting:
            return
        ref = u.remote_ref
        if chains[u.local_sha][0][0] != "commit":
            self.add("standing-branch", [f"{ref}: {u.local_sha[:12]} is a tag object; a "
                                         "standing branch takes a commit, the tip of a "
                                         "local branch"])
            return
        local = _HEADS + ref[len(_HEADS) + len(pattern) - 1:]
        tip = self.branch_tip(local)
        if tip != u.local_sha:
            where = f"is at {tip[:12]}" if tip else "does not exist here"
            self.add("standing-branch", [f"{ref}: a branch under {pattern} goes out only "
                                         f"at the tip of {local}, which {where}, not "
                                         f"{u.local_sha[:12]}"])

    def branch_tip(self, ref: str) -> str | None:
        """The commit the local branch `ref` (`refs/heads/x`) points at, or None when there
        is no such branch. Read exactly: `rev-parse` alone would take
        `refs/tags/refs/heads/x` or `refs/remotes/refs/heads/x` when the branch is
        missing."""
        if self.git("show-ref", "--verify", "--quiet", ref).returncode != 0:
            return None
        done = self.git("rev-parse", "--verify", "--quiet", "--end-of-options",
                        f"{ref}^{{commit}}")
        return done.stdout.decode("ascii").strip() if done.returncode == 0 else None

    def judge_branch(self, u, branch: str, *, deleting: bool, creating: bool, here) -> None:
        ref = u.remote_ref
        if deleting:
            if branch == self.main or branch in self.protected:
                self.add("deleted", [f"{ref}: {branch} is never deleted"])
                return
            main = self.tracking(self.main)
            if u.remote_sha not in here or main is None:
                self.add("fetch-first", [
                    f"{ref}: can't tell whether {branch} is merged into {self.main}; "
                    f"{self.fetch_fix()}"])
            elif not self.is_ancestor(u.remote_sha, main):
                self.add("deleted", [
                    f"{ref}: {branch} is not merged into {self.main} as last fetched; a "
                    f"branch is deleted only once merged (if it was merged on the remote "
                    f"since, {self.fetch_fix()})"])
            return
        if creating:
            return
        if u.remote_sha not in here:
            self.add("fetch-first", [f"{ref}: the remote's tip isn't here; "
                                     f"{self.fetch_fix()}"])
        elif not self.is_ancestor(u.remote_sha, u.local_sha):
            self.add("rewrite", [f"{ref}: the push would rewrite {branch}; a public "
                                 "branch is never rewritten"])

    def judge_names(self) -> None:
        from moxi_secrets import scan_lines

        from moxi_publishing.content import SETS, _masked

        names = [u.remote_ref for u in self.updates]
        hits: dict[int, list] = {}
        for hit in scan_lines([(REF_PATH, n, name) for n, name in enumerate(names, 1)],
                              SETS):
            hits.setdefault(hit.line, []).append(hit.hit)
        for n, found in sorted(hits.items()):
            shown = _masked(names[n - 1], found)
            for hit in found:
                self.add("unchecked" if hit.rule == "unscanned" else "ref-name",
                         [f"the ref name {shown}: {hit.set}/{hit.rule}"])

    # -- what is made public --------------------------------------------------------------

    def read_outgoing(self) -> bool:
        """Set `commits` to what the push address lacks, through repo's reader, and
        `unanswered` when it went on without the address's answer. False after a reason
        was added: the address gave no answer, and the reason names no commit or file."""
        from moxi_repo.api import Unanswered, outgoing

        try:
            found = outgoing(self.ctx.git, self.remote, self.updates, url=self.url)
        except Unanswered as exc:
            said = str(exc).rstrip(".")  # git's own reason may end in a full stop
            self.add("no-answer", [f"{said}. Push again once it answers; {exc.fix} shows "
                                   "what git says. If your key has a passphrase, load it "
                                   "into ssh-agent"])
            return False
        self.commits, self.unanswered = list(found.commits), found.unanswered
        return True

    def judge_commits(self, commits: list[str]) -> None:
        if not commits:
            return
        from moxi_publishing import content, message

        batches = content.added(self.git, commits=commits,
                                want=("headers", "lines", "message", "paths"))
        drop = self.message_keys(message.DROP_TRAILER)
        passed = self.message_keys(message.PASS_TRAILER)
        own = _own_identity()
        from moxi_repo.api import commit_rules_problems

        for batch in batches:
            short, headers, text = batch.commit[:12], batch.headers, batch.message
            committer = _identity(dict(headers).get("committer", ""))
            self.judge_headers(short, headers, skip=("tree", "parent"))
            judged = message.judge(text, passed=passed, whole=True)
            self.add_message(short, judged)
            if own is None or _same(committer, own):
                for n, line in enumerate(text.split("\n"), 1):
                    key = message.trailer_key(line)
                    if key is not None and key.lower() in drop | passed:
                        self.add("trailer", [
                            f"{short} message line {n}: {key} is still there, so a "
                            "commit-msg hook didn't run on this commit; reword it"])
            self.add("message", [f"{short} message: {problem}"
                                 for problem in commit_rules_problems(self.ctx.root, text)])
        self.judge_content(batches, content)

    def message_keys(self, setting: str) -> set[str]:
        """The trailer keys of one of the message piece's settings in this repo, read from
        the repo's git config whether or not that piece is enabled."""
        from moxi_publishing.message import PIECE_ID as MESSAGE

        done = self.git("config", "--get-all", f"moxi-repo.piece.{MESSAGE}.{setting}")
        if done.returncode not in (0, 1):
            from moxi_publishing.content import ScanError, _first_line

            raise ScanError(f"git config failed: {_first_line(done.stderr)}")
        values = done.stdout.decode("utf-8", "surrogateescape").split("\n")
        return {v.strip().lower() for v in values if v.strip()}

    def judge_content(self, batches, content) -> None:
        """Each commit's added lines and new names, as repo's reader gives them, with the
        allowlists of that commit's own tree."""
        public, residue = content.PUBLIC_ALLOW, content.RESIDUE_ALLOW
        specs = [f"{batch.commit}:{name}" for batch in batches for name in (public, residue)]
        blobs = content.read_blobs(self.git, specs)
        private = os.path.join(self.ctx.common_dir, content.PRIVATE_ALLOW)
        for batch in batches:
            sha = batch.commit
            names = [name for _, name in batch.paths]
            allow, pairs = content.allowlists(blobs, f"{sha}:{public}", f"{sha}:{residue}",
                                              private)
            for key, line in content._judge_reasons(batch.lines, names, allow=allow,
                                                   residue=pairs):
                self.add("unchecked" if key == "unscannable" else "content",
                         [f"{sha[:12]} {line}"])

    def judge_tags(self, chains) -> None:
        for u in self.updates:
            if _zero(u.local_sha):
                continue
            for kind, data in chains[u.local_sha]:
                if kind == "tag":
                    self.judge_tag(f"tag {u.remote_ref}", data)

    # -- whole trees once the private names change ---------------------------------------

    def judge_whole_trees(self) -> None:
        """The whole tree at each branch tip the push creates or moves, when the private
        names changed since the last passing whole-tree scan (see WHOLE TREES)."""
        from moxi_secrets import names_fingerprint

        from moxi_publishing import content

        tips = [(u.remote_ref, u.local_sha) for u in self.updates
                if u.remote_ref.startswith(_HEADS) and not _zero(u.local_sha)]
        if not tips:
            return
        fingerprint = names_fingerprint()
        tips = [(ref, sha) for ref, sha in tips
                if _recorded(self.git, ref[len(_HEADS):]) != fingerprint]
        if not tips:
            return
        trees: dict[str, str] = {}
        for ref, sha in tips:
            tree = self.checked("rev-parse", "--verify", "--end-of-options",
                                f"{sha}^{{tree}}").decode("ascii").strip()
            trees.setdefault(tree, f"{ref} at {sha[:12]}")
        found = []
        has_unscanned = False
        for tree, where in trees.items():
            for key, line in content._tree_reasons(self.git, tree):
                found.append(f"{where}: {line}")
                has_unscanned |= key == "unscannable"
        if not found:
            self.names_scanned = (fingerprint, [ref[len(_HEADS):] for ref, _ in tips])
            return
        from moxi_repo.api import quote_arg

        root = quote_arg(self.ctx.root or ".")
        self.add("unchecked" if has_unscanned else "whole-tree", [
            "the private names changed since the last whole-tree scan of a branch pushed "
            "(or it has none yet), so the whole tree at its new tip was scanned, and it "
            "holds:",
            *found,
            "this text is already public in earlier commits; the push is refused so a new "
            "tip doesn't publish it again. Take it out in a new commit, or allow it: in "
            f"the repo's allowlist ({content.PUBLIC_ALLOW}, or {content.PRIVATE_ALLOW} in "
            "its git folder), or for a name, in secrets' private_names.allowed (moxi "
            "config set secrets private_names.allowed --add TEXT). moxi publishing scan "
            f"{root} shows what is left"])

    # -- main moves only to a commit CI passed on a standing branch ---------------------

    def judge_main(self) -> None:
        """`main_ci` for each ref line that creates or moves `main`, only where
        `to_publishing` holds."""
        if not self.to_publishing():
            return
        for u in self.updates:
            if u.remote_ref == _HEADS + self.main and not _zero(u.local_sha):
                self.add("main-ci", main_ci(self.git, u.local_sha, main=self.main,
                                            patterns=self.standing.patterns,
                                            github=self.github(), root=self.ctx.root,
                                            remote=self.shown_remote))

    def run(self) -> None:
        if self.standing.problems:
            from moxi_repo.api import quote_arg

            root = quote_arg(self.ctx.root or ".")
            self.add("standing-setting", [
                *self.standing.problems,
                f"no push goes out while {STANDING_BRANCH} holds a value that is not a "
                f"good pattern (a fixed prefix ending in / then *, matching neither "
                f"{self.main} nor a protected branch); fix it with moxi publishing enable "
                f"{root} --set '{STANDING_BRANCH}=ci/*', or remove it with --set "
                f"{STANDING_BRANCH}="])
            return
        self.judge_leftover()
        if self.reasons:
            return
        self.judge_names()
        chains = self.chains()
        self.judge_refs(chains)
        self.judge_main()
        if not self.read_outgoing():
            return
        from moxi_repo.api import in_parts

        before = len(self.reasons)
        for part in in_parts(self.commits, self.url):
            self.judge_commits(list(part))
        if self.unanswered and len(self.reasons) > before:
            self.add("no-answer", [f"{self.unanswered.rstrip('.')}, so commits it may "
                                   "already have were checked too"])
        self.judge_tags(chains)
        if not self.reasons:
            self.judge_whole_trees()

    def record(self) -> dict:
        import datetime

        return {"time": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
                "repo": self.ctx.root, "remote": self.shown_remote, "url": self.shown_url,
                "word": self.word, "refs": [self.ref_entry(u) for u in self.updates],
                "commits": self.commits}

    def ref_entry(self, u) -> dict:
        entry = {"local_ref": u.local_ref, "local_sha": u.local_sha,
                 "remote_ref": u.remote_ref, "remote_sha": u.remote_sha}
        pattern = self.standing.match(u.remote_ref)
        if pattern:
            entry["standing"] = pattern
        return entry


def main_ci(git, commit: str, *, main: str, patterns, github: str | None,
            root: str | None = None, remote: str = "origin", web=None) -> list[str]:
    """Why `main` can't move to `commit`, or nothing: it moves only when GitHub has, at
    `commit`, a run of the root `pyproject.toml`'s `check-workflow` (read at `commit`) from
    a push to a branch a standing pattern in `patterns` matches, whose `check-job` (read
    at `commit`) concluded `success` in the run's latest attempt. `git(*args)` runs git
    with bytes on stdout; `web` is a `tags.Web`, by default the tag gate's. Each read that
    fails, a missing setting, `github` None and no pattern refuse, naming which."""
    from urllib.parse import quote

    from moxi_publishing import tags

    label, short = f"{_HEADS}{main}", commit[:12]
    if not patterns:
        fix = f"moxi publishing enable {root} --set '{STANDING_BRANCH}=ci/*'" if root \
            else f"set {STANDING_BRANCH}"
        return [f"{label}: moves only to a commit whose check passed on a standing branch, "
                f"and the push piece's {STANDING_BRANCH} setting names none; {fix}"]
    try:
        table = tags.release_table(git, commit)
    except tags.ReleaseError as exc:
        return [f"{label}: the check {main} waits for can't be read at {short}: {exc}"]
    workflow, job = table.get(tags.CHECK_WORKFLOW), table.get(tags.CHECK_JOB)
    for key, value in ((tags.CHECK_WORKFLOW, workflow), (tags.CHECK_JOB, job)):
        if not isinstance(value, str) or not value.strip():
            return [f"{label}: [tool.{tags.TABLE}] at {short} has no {key}, so nothing "
                    f"says which check {main} waits for"]
    if not github:
        return [f"{label}: {GITHUB_KEY} is unset, so GitHub can't be asked whether "
                f"{job} passed at {short}"]
    standing = Standing({STANDING_BRANCH: list(patterns), MAIN: [main]})
    web = web if web is not None else tags.default_web()
    try:
        runs = web.github_pages(f"/repos/{github}/actions/workflows/{quote(workflow)}/runs"
                                f"?head_sha={commit}&event=push", "workflow_runs",
                                f"{workflow}'s runs at {short}")
        for run in runs:
            if not isinstance(run, dict) or run.get("head_sha") != commit or run.get(
                    "event") != "push" or not isinstance(run.get("head_branch"), str) \
                    or not standing.match(_HEADS + run["head_branch"]):
                continue
            # The jobs list's default filter is `latest`: the jobs of the run's latest
            # attempt, so a re-run reads as its last attempt went.
            jobs = web.github_pages(f"/repos/{github}/actions/runs/{run.get('id')}/jobs",
                                    "jobs", f"the jobs of run {run.get('id')}")
            for one in jobs:
                name = one.get("name", "") if isinstance(one, dict) else ""
                if (name == job or name.startswith(job + " (")) and one.get(
                        "conclusion") == "success":
                    return []
    except tags.ReleaseError as exc:
        return [f"{label}: {exc}, so whether {job} passed at {short} can't be told"]
    first = standing.patterns[0][:-1] + main
    return [f"{label}: no {workflow} run from a push to {' or '.join(standing.patterns)} "
            f"at {short} has {job} concluded success, and {main} moves only to a commit "
            f"whose {job} passed there. Push the commit to a standing branch first (git "
            f"push {remote} +{main}:refs/heads/{first}) and push {main} once {job} passed "
            f"there, or move {main} to an earlier commit that passed (git push {remote} "
            f"<commit>:refs/heads/{main})"]


def _own_identity() -> tuple[str, str] | None:
    """secrets' `author.name` and `author.email`, or None when both are empty: then every
    commit counts as the repo's own."""
    from moxi_secrets import private_names

    names = private_names()
    if not names.author_name.strip() and not names.author_email.strip():
        return None
    return names.author_name.strip(), names.author_email.strip()


def _same(identity: tuple[str, str], own: tuple[str, str]) -> bool:
    """Whether a header's (name, email) is the repo's own identity: by email when secrets
    has one, else by name, ignoring case."""
    if own[1]:
        return identity[1].casefold() == own[1].casefold()
    return identity[0].casefold() == own[0].casefold()


def _config_failed(done) -> None:
    if done.returncode not in (0, 1):
        from moxi_publishing.content import ScanError, _first_line

        raise ScanError(f"git config failed: {_first_line(done.stderr)}")


def _recorded(git, branch: str) -> str | None:
    """`branch`'s record (`names_scanned_key`) in the repo `git(*args)` runs in, or None
    when unset or blank. Raises `content.ScanError` when git config can't be read."""
    done = git("config", "--get", names_scanned_key(branch))
    _config_failed(done)
    value = done.stdout.decode("utf-8", "surrogateescape").strip()
    return value or None


def _all_recorded(git) -> dict[str, str]:
    """Every branch's record in the repo by branch name, blank ones left out. Raises
    `content.ScanError` when git config can't be read."""
    # git reads a POSIX extended regex; both names are plain letters and `-`.
    pattern = rf"^{_RECORDS}\..*\.{NAMES_SCANNED}$"
    done = git("config", "--get-regexp", pattern)
    _config_failed(done)
    head, tail = len(_RECORDS) + 1, len(NAMES_SCANNED) + 1
    out = {}
    for line in done.stdout.decode("utf-8", "surrogateescape").splitlines():
        key, _, value = line.partition(" ")
        if value.strip() and len(key) > head + tail:
            out[key[head:-tail]] = value.strip()
    return out


def _branches_held(git) -> set[str]:
    """The branch names the repo still knows: its own branches, and each remote's
    branches as its last fetch or push left them. Raises `content.ScanError` when git
    can't list them."""
    from moxi_publishing.content import ScanError, _first_line

    remotes = git("remote")
    refs = git("for-each-ref", "--format=%(refname)", _HEADS, "refs/remotes/")
    for done in (remotes, refs):
        if done.returncode != 0:
            raise ScanError(f"git can't list the repo's branches: "
                            f"{_first_line(done.stderr)}")
    prefixes = [f"refs/remotes/{name}/" for name in
                remotes.stdout.decode("utf-8", "surrogateescape").split()]
    return {ref[len(prefix):]
            for ref in refs.stdout.decode("utf-8", "surrogateescape").splitlines()
            for prefix in [_HEADS, *prefixes] if ref.startswith(prefix)}


def scan_owed(root: str) -> bool | None:
    """Whether a push from the repo at `root` owes a whole-tree scan for the private names
    as they are now: no branch has a record yet, or a branch's record differs from them.
    Only the records of branches the repo still holds count, as its own branches or as a
    remote's (`_branches_held`): a record left by a branch gone from both is never pushed
    again, so it owes nothing. (A branch with no record of its own is scanned whole at its
    first push in any case.) None when the list, the repo's git config or its branches
    can't be read."""
    import subprocess

    from moxi_repo.api import git as _git
    from moxi_secrets import SetUnavailable, names_fingerprint

    from moxi_publishing.content import ScanError

    try:
        fingerprint = names_fingerprint()
        def run(*args):
            return _git(root, *args, binary=True)

        held = _branches_held(run)
        records = [value for branch, value in _all_recorded(run).items() if branch in held]
    except (SetUnavailable, ScanError, OSError, subprocess.SubprocessError):
        return None
    return not records or any(value != fingerprint for value in records)


def _write_records(git, fingerprint: str, branches: list[str]) -> None:
    """Write `fingerprint` to each branch's record. A write that fails leaves the old
    record, so the next push of that branch scans again."""
    for branch in branches:
        git("config", names_scanned_key(branch), fingerprint)


def _drop_records(git, branches: list[str]) -> None:
    """Drop the record of each branch the push deleted; one not there is left."""
    for branch in branches:
        git("config", "--unset-all", names_scanned_key(branch))


def _update_repo() -> str:
    """The command that updates moxi-repo in the environment this piece runs in."""
    import sys
    from pathlib import Path

    if (Path(sys.prefix) / "uv-receipt.toml").is_file():
        return "uv tool upgrade moxi"
    return f"{sys.executable} -m pip install --upgrade moxi-repo"


def older_repo(what: str) -> list[str]:
    """The refusal for `what` when the moxi-repo here lacks the reader of what a push
    sends (`outgoing`, with `shown_url` and `redacted`), else nothing. A piece refuses
    these lines under its declared reason `repo-too-old`."""
    from moxi_repo import api

    if all(hasattr(api, name) for name in ("outgoing", "in_parts", "shown_url", "redacted",
                                           "Unanswered")):
        return []
    return [f"publishing's {what} needs a newer moxi-repo, one that asks the push address "
            "what it has", f"fix: {_update_repo()}"]


def log_path():
    """The push log."""
    from moxi.paths import Layout

    return Layout("publishing").state_dir() / LOG_FILE


def _log(record: dict) -> None:
    from moxi.files import append_record

    # No size limit: a first push may send many commits, and a line too long for a limit
    # would refuse a push that passed.
    append_record(log_path(), record, max_bytes=None, durable=True)


def pre_push(ctx):
    """The piece."""
    from moxi_repo.api import Outcome

    from moxi_publishing.message import is_public, no_flag

    if not is_public(ctx):
        return no_flag(ctx, PIECE_ID)
    older = older_repo("push piece")
    if older:
        return Outcome.refuse(*older, "Nothing was pushed.", reason="repo-too-old")
    push = _Push(ctx)
    try:
        push.run()
    except Exception as exc:  # noqa: BLE001 - every failure to judge refuses, named
        return Outcome.refuse(push.redacted(
            f"this push can't be checked, so it is refused: {exc}"), reason="unchecked")
    if push.reasons:
        # A reason may carry git's own message, which can name the push URL whole.
        return Outcome.refuse("this repo is public, and this push can't go:",
                              *map(push.redacted, push.reasons), "Nothing was pushed.",
                              reason=push.keys[0])
    try:
        _log(push.record())
    except (OSError, ValueError) as exc:
        return Outcome.refuse(f"the push log can't be written, so the push is refused: "
                              f"{exc}", reason="log")
    if push.names_scanned:
        try:
            _write_records(push.git, *push.names_scanned)
        except Exception:  # noqa: BLE001 - the push passed; the next one scans again
            pass
    deleted = [u.remote_ref[len(_HEADS):] for u in push.updates
               if u.remote_ref.startswith(_HEADS) and _zero(u.local_sha)]
    if deleted:
        try:
            _drop_records(push.git, deleted)
        except Exception:  # noqa: BLE001 - a stale record only costs a scan, if any
            pass
    return Outcome.ok()


__all__ = ["PUSH", "PIECE_ID", "MAIN", "PROTECTED", "WORD_REQUIRED", "FREE_REF",
           "STANDING_BRANCH", "GITHUB_KEY", "NAMES_SCANNED", "WORD_ENV", "MAX_TAGS",
           "LOG_FILE", "Standing", "given_word", "names_scanned_key",
           "github_repo", "standing_problem", "main_ci", "log_path", "judge_history",
           "pre_push", "scan_owed"]
