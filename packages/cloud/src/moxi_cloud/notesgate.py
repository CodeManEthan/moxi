"""Register and run the pre-push check in a watched notes clone."""

from __future__ import annotations

import contextlib
import os
import re
from pathlib import Path
from subprocess import TimeoutExpired
from types import SimpleNamespace

from moxi import modules

from . import git, notesedits, notestree
from .gitpieces import NOTES_GATE

_EVENT = "pre-push"
_UPGRADE = "Update moxi-repo in this session, then run moxi doctor cloud."
_CREDENTIALS = ("credentials",)
#: Set to `LAST_PASS` by the watcher around its last pass at a stop, and by nothing else: the
#: gate's git hook inherits it from the watcher's push.
LAST_PASS_ENV = "MOXI_CLOUD_LAST_PASS"
LAST_PASS = "1"
#: The seconds an origin has to answer in the last pass, which has half a minute for every
#: clone. In any other pass the gate's question has repo's own budget.
LAST_PASS_ASK_S = 5.0
#: What the gate's refusal of the watcher's own ref starts with. Its commits passed the
#: watcher's scan, so the finding is one the address no longer has, or never had.
NOT_THERE = "The push would carry a credential the push address doesn't have."
_UNREADABLE = "Git couldn't read the commits to push."


class _ScanUnavailable(Exception):
    """The credentials scan raised or could not finish."""


def _addresses(clone, *, push: bool) -> tuple[str, ...]:
    args = ["remote", "get-url", "--all"]
    if push:
        args.append("--push")
    ran = git.run([*args, "origin"], cwd=clone)
    return tuple(ran.out.splitlines()) if ran.ok else ()


def _one_address(clone) -> str | None:
    fetch, push = _addresses(clone, push=False), _addresses(clone, push=True)
    return fetch[0] if len(fetch) == 1 and fetch == push else None


def registration(path: str, repo) -> tuple[list[str], str | None]:
    """Register a missing gate or repair its hook if repo can. Return warnings
    and the common git directory of the indexed clone."""
    if not modules.load("repo", interface=6).ok:
        return [f"moxi-repo is too old or can't load the notes push gate. {_UPGRADE}"], None
    common_dir = None
    try:
        status, = repo.status(path)
        common_dir = status["common_dir"] if status["indexed"] else None
        piece = next((piece for piece in status["pieces"] if piece["id"] == NOTES_GATE), None)
        if piece and not piece["enabled"]:
            return [f"the notes push gate is disabled. Run moxi repo git-hooks enable "
                    f"{repo.quote_arg(status['root'])} {NOTES_GATE} to turn it on."], common_dir
        problems = _problems(status)
        writes = None
        if piece is None:
            writes = repo.add(path, NOTES_GATE)
        elif any(problem.refresh for problem in problems):
            writes = repo.refresh(path)
        if writes is not None:
            status, = repo.status(path)
            common_dir = status["common_dir"] if status["indexed"] else None
            problems = _problems(status)
            if not any(piece["id"] == NOTES_GATE for piece in status["pieces"]):
                return [f"the notes push gate isn't registered. {' '.join(writes.problems)} "
                        "Run moxi doctor cloud after fixing the problem."], common_dir
        event = status["events"].get(_EVENT, {})
        lines = [str(problem) for problem in problems]
        if event.get("chain_line") == "needed":
            lines.append("Git doesn't run the notes push gate here. "
                         f"Add this line to {event['hook']}: {event['line']}")
        if _one_address(path) is None:
            lines.append("Origin needs one matching fetch and push address to reuse a "
                         "credential already in its notes. Check git remote -v.")
        return lines, common_dir
    except (repo.Failure, OSError, TimeoutExpired) as exc:
        why = f"Git took longer than {exc.timeout:g} s" if isinstance(exc, TimeoutExpired) else exc
        return [f"the notes push gate couldn't be registered or checked ({why}). "
                "Run moxi doctor cloud after fixing the problem."], common_dir


def _problems(status: dict) -> list:
    return [problem for problem in status["problems"]
            if problem.piece in (None, NOTES_GATE) and problem.event in (None, _EVENT)]


def forget_gone(common_dir: str | None, repo) -> None:
    """Drop an indexed clone only after its common git directory has gone."""
    if common_dir and not Path(common_dir).exists():
        try:
            if repo.indexed_at(common_dir):
                repo.remove(common_dir)
        except (repo.Failure, OSError, TimeoutExpired):
            pass


def pre_push(ctx):
    """Scan outgoing commits for credentials unless the watcher already judged them."""
    outcome = modules.load("repo", interface=1).api.Outcome
    updates = [update for update in ctx.updates if update.local_ref != "(delete)"]
    if not updates:
        return outcome.ok()
    found = modules.load("repo", interface=6)
    if not found.ok:
        return _failure(outcome, _UPGRADE, "scan-unavailable")
    repo = found.api
    if len(ctx.args) < 2 or not ctx.args[1]:
        return _failure(outcome, "Git didn't give the hook a push address.", "unreadable")
    remote, address = ctx.args[:2]

    try:
        made = [_watcher_made(ctx, address, update) for update in updates]
        is_watchers = None not in made
        tips_there: set[str] = set()
        sends = [repo.outgoing(ctx.git, remote, (update,), url=address) if own is None else
                 _watcher_sends(repo, ctx, remote, address, update, own, tips_there,
                                **_budget(is_watchers=is_watchers))
                 for update, own in zip(updates, made, strict=True)]
        commits = dict.fromkeys(commit for sent in sends for commit in sent.commits)
        if not commits:
            return outcome.ok()
        secrets = modules.load("secrets", interface=1)
        if not secrets.ok:
            return _failure(outcome, "The credentials scan needs moxi-secrets.",
                            "scan-unavailable")

        def scan(text, place):
            return ([repo.ScanMatch(hit, hit.line, matched=matched)
                     for hit, matched in credential_matches(secrets.api, text, place)],
                    False)

        judged = repo.scan_push(ctx.git, commits, address, scan)
        if judged.incomplete:
            raise _ScanUnavailable
        is_silent = any(sent.unanswered for sent in sends)

        def address_has(tip):
            if is_watchers:
                return tip in tips_there
            return not is_silent and _address_has(repo, ctx, remote, address, tip)

        allow = Allowance(ctx.root, secrets.api, repo, ctx.git, address=address,
                          address_has=address_has)
        if findings := _outside_allowance(allow, judged.findings):
            return _refuse_findings(ctx, outcome, secrets.api, findings,
                                    kept=made[0][0].path if is_watchers else None)
    except repo.Unanswered as exc:
        return _failure(outcome, "The push address didn't say which commits it has.",
                        "no-answer", f"Run {exc.fix} to see what Git says.")
    except (repo.ReadError, OSError, TimeoutExpired):
        return _failure(outcome, _UNREADABLE, "unreadable")
    except _ScanUnavailable:
        return _failure(outcome, "The credentials scan couldn't finish.", "scan-unavailable")
    return outcome.ok()


def _watcher_tree(ctx, address, update) -> notestree.Tree | None:
    prefix = f"refs/heads/{notestree.BRANCH_PREFIX}"
    branch_id = update.remote_ref.removeprefix(prefix)
    if (not update.remote_ref.startswith(prefix)
            or update.local_ref not in (update.remote_ref, update.local_sha)
            or not re.fullmatch(r"[a-z0-9-]+", branch_id) or not ctx.root
            or _addresses(ctx.root, push=True) != (address,)):
        return None
    try:
        tree = notestree.find(notestree.trees_dir() / branch_id)
        if tree and ctx.common_dir:
            clone = notesedits.Clone(tree.path)
            if os.path.samefile(clone.common_dir, ctx.common_dir):
                return tree
    except (notesedits.NotCounted, OSError):
        pass
    return None


def _watcher_made(ctx, address, update) -> tuple[notestree.Tree, set[str]] | None:
    """The watcher's tree and the commits it made, when `update` pushes the watcher's ref
    and holds no other commit since the tree's base."""
    from . import watch

    tree = _watcher_tree(ctx, address, update)
    commits = watch._watcher_commits(tree, update.local_sha) if tree else None
    return None if commits is None else (tree, commits)


@contextlib.contextmanager
def last_pass_marked(*, last: bool):
    """Tell the push gate, through the environment its git hook gets, whether this is the
    last pass, where time is short. Any other pass has no mark, not even one inherited."""
    os.environ.pop(LAST_PASS_ENV, None)
    if last:
        os.environ[LAST_PASS_ENV] = LAST_PASS
    try:
        yield
    finally:
        os.environ.pop(LAST_PASS_ENV, None)


def _budget(*, is_watchers: bool) -> dict:
    """The budget for `repo.outgoing`: the short one for the watcher's own push in its last
    pass, else none, which leaves repo's default."""
    is_short = is_watchers and os.environ.get(LAST_PASS_ENV) == LAST_PASS
    return {"budget_s": LAST_PASS_ASK_S} if is_short else {}


def _watcher_sends(repo, ctx, remote, address, update, own, tips_there: set[str], **budget):
    """Repo's `Outgoing` answer for the commits of the watcher's `update` to scan. It has
    none when the watcher made all it sends; `own` is what `_watcher_made` says of the
    update. The cached default tip goes into `tips_there` when the address has it.

    The address is asked once at most, so one `budget` covers all that is asked about the
    push, and repo's default ends before the committer's limit for a push does."""
    tree, commits = own
    if update.remote_sha.strip("0"):
        try:
            there = ctx.git("--no-replace-objects", "merge-base", "--is-ancestor",
                            tree.base, update.remote_sha, timeout_s=git.LOCAL_TIMEOUT_S)
        except (OSError, TimeoutExpired):
            pass
        else:
            if there.returncode == 0:
                return repo.Outgoing(())
    # A new ref has no old tip in the push negotiation. Cached tracking refs alone can't
    # prove that this address has the base of the watcher's tree, nor the default tip whose
    # notes the watcher's scan allowed findings by. One question covers both.
    asked = [update]
    if tip := _default_tip(ctx.root):
        asked.append(SimpleNamespace(local_sha=tip, remote_sha=update.remote_sha))
    answer = repo.outgoing(ctx.git, remote, asked, url=address, **budget)
    lacking = set(answer.commits)
    if tip and tip not in lacking and not answer.unanswered:
        tips_there.add(tip)
    if commits.issuperset(lacking):
        return repo.Outgoing(())
    # With no remote and no address repo asks nothing and gives all the update reaches.
    reached = repo.outgoing(ctx.git, "", (update,)).commits
    return repo.Outgoing(tuple(commit for commit in reached if commit in lacking),
                         answer.unanswered)


def _default_tip(clone) -> str | None:
    """The commit the clone's tracking ref of origin's default branch names."""
    from . import watch

    ref = watch._default_ref(clone)
    return watch._tip(clone, ref) if ref else None


def _address_has(repo, ctx, remote, address, tip) -> bool:
    """Whether the push address says it has every commit of `tip`. False when it can't say."""
    asked = SimpleNamespace(local_sha=tip, remote_sha="")
    try:
        return not repo.outgoing(ctx.git, remote, (asked,), url=address).commits
    except (repo.ReadError, OSError, TimeoutExpired):
        return False


def credential_matches(secrets, text, path) -> list:
    """The credentials hits and the text of each match, for in-memory comparison."""
    return [(hit, text[hit.start:hit.end]) for hit in _hits(secrets, text, path)]


def _hits(secrets, text, path):
    try:
        hits = secrets.scan(text, _CREDENTIALS, path=path)
    except Exception as exc:  # noqa: BLE001 -- scanner errors may contain the text it read
        raise _ScanUnavailable from exc
    if any(hit.rule == "unscanned" for hit in hits):
        raise _ScanUnavailable
    return hits


class Allowance:
    """Allow file text findings already in a note at origin's cached default tip.

    Origin must have a single matching fetch and push address. The gate also supplies the
    push address, which must match, and `address_has`, which says whether that address has
    a commit. An address without the whole cached tip gets no allowance, since the tip may
    come from the address origin had before, or from a history that was rewritten since.

    `repo` is its API and `run_git` the git its hooks and prepare steps get. The notes are
    read in one batch where that API has `blob_contents`, else one by one, and each is read
    and cleaned once for all findings.
    """

    def __init__(self, clone, secrets, repo, run_git, *, address: str | None = None,
                 address_has=None):
        self.clone = clone
        self.secrets = secrets
        self.repo = repo
        self.run_git = run_git
        self.address = address
        self._address_has = address_has
        self._tip: str | None = None
        self._tip_is_there: bool | None = None
        self._notes = None
        self._texts: dict[str, str] = {}
        self._shown: dict[str, str] = {}
        self._passed_over: dict[str, bool] = {"\\": True}

    def _read(self, *args) -> str:
        ran = git.run(["--no-replace-objects", *args], cwd=self.clone)
        if not ran.ok:
            raise OSError(f"Git couldn't read the default branch's notes with {args[0]}.")
        return ran.answer.text

    def _tip_notes(self) -> dict[str, str]:
        address = _one_address(self.clone)
        if address is None or self.address not in (None, address):
            return {}
        self._tip = _default_tip(self.clone)
        if self._tip is None:
            return {}
        notes = {}
        for entry in self._read("ls-tree", "-rz", self._tip, "--",
                                notesedits.NOTES_DIR).split("\0"):
            meta, _, path = entry.partition("\t")
            if meta.startswith("100") and path.startswith("notes/"):
                notes[path] = meta.split()[2]
        return notes

    def _load(self, blobs) -> None:
        """Read the texts of the `blobs` not read yet."""
        missing = [blob for blob in blobs if blob not in self._texts]
        if not missing:
            return
        batch = getattr(self.repo, "blob_contents", None)
        if batch is None:
            self._texts.update((blob, self._read("cat-file", "blob", blob)) for blob in missing)
            return
        try:
            found = batch(self.run_git, missing)
        except self.repo.ReadError as exc:
            raise OSError(f"Git couldn't read the default branch's notes ({exc}).") from exc
        self._texts.update((blob, raw.decode("utf-8", "surrogateescape"))
                           for blob, raw in found.items())

    def remaining(self, path: str, matches) -> list:
        """Return the hits that no note at the tip already has at this scan path."""
        if not matches or not path.startswith("notes/") or not self.clone:
            return [hit for hit, _ in matches]
        if self._notes is None:
            self._notes = self._tip_notes()
        wanted = {(hit.rule, hit.fingerprint): matched for hit, matched in matches}
        near = tuple(dict.fromkeys(self._notes[name]
                                   for name in (path, notesedits.copied_from(path))
                                   if name in self._notes))
        self._load(near)
        self._clear(wanted, near, path)
        if wanted:
            others = [blob for blob in dict.fromkeys(self._notes.values()) if blob not in near]
            self._load(others)
            self._clear(wanted, self._may_match(others, wanted.values()), path)
        left = [hit for hit, _ in matches if (hit.rule, hit.fingerprint) in wanted]
        if len(left) == len(matches) or self._tip_holds():
            return left
        return [hit for hit, _ in matches]

    def _tip_holds(self) -> bool:
        """Whether the push address has the cached tip, asked once, and only when a finding
        would be allowed by it. The watcher's scan has no push address and asks nothing."""
        if self._tip_is_there is None:
            self._tip_is_there = self._address_has is None or self._address_has(self._tip)
        return self._tip_is_there

    def _clear(self, wanted: dict, blobs, path: str) -> None:
        """Take out of `wanted` each finding the scan makes in one of `blobs` at `path`."""
        for blob in blobs:
            for hit in _hits(self.secrets, self._texts[blob], path):
                wanted.pop((hit.rule, hit.fingerprint), None)
            if not wanted:
                return

    def _may_match(self, blobs, values):
        """The `blobs` whose text holds one of `values`, both without the characters the
        scan sees through. The scan's rule and fingerprint still decide."""
        shown = [clean for clean in map(self._visible, values) if clean]
        for blob in blobs:
            if blob not in self._shown:
                self._shown[blob] = self._visible(self._texts[blob])
            if any(clean in self._shown[blob] for clean in shown):
                yield blob

    def _visible(self, text: str) -> str:
        # Each distinct character is judged once, then taken out by one replace.
        for c in set(text):
            if c not in self._passed_over:
                self._passed_over[c] = self.secrets.seen_through(c)
            if self._passed_over[c]:
                text = text.replace(c, "")
        return text


def _outside_allowance(allow, findings) -> list:
    return [finding for finding in findings
            if finding.kind != "file"
            or allow.remaining(finding.path, [(finding.hit, finding.matched)])]


def _saving() -> str:
    from . import watch

    return ("The watcher saves your notes without this push." if watch.watcher_running()
            else "Run moxi doctor cloud.")


def _failure(outcome, line: str, reason: str, *more: str):
    return outcome.refuse(line, "Nothing was pushed.", _saving(), *more, reason=reason)


def history_fix(notes_from) -> str:
    """Why the watcher's own ref is refused and the way on, for a person. `notes_from` is
    where this session's notes still are."""
    return ("The export's history was rewritten or origin's address changed. This session's "
            f"notes are still in {notes_from}. If the address is wrong, set it back with git "
            "remote set-url origin. If not, make a fresh clone of the export and copy this "
            "session's notes into its notes folder.")


def _refuse_findings(ctx, outcome, secrets, findings, *, kept=None):
    """Refuse a push for its findings. `kept` is the watcher's tree when the push is its own."""
    from . import watch

    # A file can have an unsafe name that was already present at the address.
    places = {}
    matched = {finding.matched for finding in findings if finding.matched}
    for finding in findings:
        path = finding.path
        if path is None or path in places:
            continue
        if finding.place != path:
            places[path] = finding.place
        elif (any(value in path for value in matched)
              or _hits(secrets, path, "@path")):
            places[path] = f"file {len(places) + 1} of {finding.commit[:12]}"
        else:
            places[path] = path

    paths = {finding.path for finding in findings}
    file = next(iter(paths)) if len(paths) == 1 else None
    if file is not None and places[file] != file:
        file = None
    lines = []
    for finding in findings:
        place = places.get(finding.path, finding.place)
        if finding.kind == "file" and place == finding.path:
            place = f"{place}:{finding.hit.line}"
        lines.append(f"  {place} credentials/{finding.hit.rule}")
    if kept is not None:
        return outcome.refuse(f"{NOT_THERE} Nothing was pushed.", *lines, history_fix(kept),
                              reason="secret", file=file)
    default = watch._default_ref(ctx.root) if ctx.root else None
    if default and (_hits(secrets, default, "@path") or any(value in default for value in matched)):
        default = None
    fixes = ["Take the value out, run git commit --amend, then push again."]
    if default:
        ref = default.removeprefix("refs/remotes/")
        fixes.append(f"If an older commit holds it, run git reset --soft {ref}, "
                     "commit again, then push.")
    fixes.append("If it is no secret, leave it for the operator to allow on their machine.")
    return outcome.refuse("The push would carry a credential. Nothing was pushed.",
                          *lines, _saving(), *fixes, reason="secret", file=file)
