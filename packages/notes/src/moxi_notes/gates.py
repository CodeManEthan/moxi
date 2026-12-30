"""notes' two gates, called by repo's git hook runner: `pre_commit` and `pre_push`.

Both judge whole blobs read from git's object store (`moxi_notes.judge`), never a diff.

**The pre-commit gate** reads the index the commit will use (a pathspec commit's own
index included) through repo's shared reader (`moxi_repo.api.read_added`, index mode),
and judges every added or changed blob. What a file with a finding does depends on the
commit:

- a hand commit under `action = leave-out`: the file is left out and the rest commits.
  Every path with a finding is unstaged; when one of them is an added file, every staged
  deletion is held back too, so a rename whose new side is left out stays where it was.
  The index is read again, and the commit is refused if a path is still staged. Each
  left-out file prints one line on stderr. When nothing would be left, the gate refuses
  without touching the index, rather than let git make an empty commit;
- a hand commit under `action = redact`: refused, one line per finding, with the fixes.
  The clean filter redacts at `git add`, so a staged blob that still holds a secret is one
  it didn't redact;
- a hand commit that concludes a merge, rebase step, cherry-pick or revert: refused under
  either action, with the fixes and the index unchanged. Unstaging there would put
  `HEAD`'s version back and drop the change the commit brings in;
- a commit by repo's committer: refused, naming the files, with the index unchanged. The
  snapshot's prepare step left out every file it judged; a finding here is content that
  changed after it, and the next pass judges it again. Nothing prints on a commit that
  passes, so a quiet pass leaves no record.

**The push gate** judges, for each ref the push updates, every commit the remote lacks,
as the push address git hands the hook lists them. Repo's shared push scanner judges the
whole blobs, messages and new names 200 commits at a time and reports progress on long
pushes. Notes separately judges each author and committer as `git log` prints them, for
private names at the path `@author`. The push gate judges
each commit's message, line by line at the path `@message`, and the name of each file the
commit adds, by its number among the commit's new files at the path `@path`, with the
credentials set only: a private name in a message or a file name is not judged. Neither
text ever prints: a hit reads `message line <n> of <commit>` or `path <n> of <commit>`,
and a file whose name holds a credential is named the same way in its own lines. Any
finding refuses the whole push. It is the backstop for whatever slips past either action.

Both gates read objects as stored, never through a replacement ref, and an identity
carries no signature output, so what is judged is what git sends.

The sets that judge files and identities are the `sets` setting. When it leaves out
`private-names`, the push gate asks whether the push URL reads without credentials;
when it does, that push is judged with `private-names` as well, without private-name
allowances, and a private-names hit refuses, naming that reason. A private or unknown
answer keeps the setting.

The gates' index writes and reads keep the git hook's index and read every path
literally, whatever the user's environment sets: they run through `moxi_repo.api.git`
with the git hook's environment and each of git's four pathspec variables set to `0`,
and each path is written `:(literal)<path>` on stdin.

Neither gate ever opens on a failure: a set that can't run, a config or a git call that
fails refuses with the reason. An allowlist that can't be read is judged as empty, and
the gate says so.

Each refusal names a reason the gate declares (`gitpieces`) for the git hooks' history.
For a refusal of file content, the history can keep `<file> adds a <rule>` for the first
finding, ending `, and N more` when there are more. It also gets `file` when only one
file had findings. Both details require a filename cleared by every set in force, as
well as the credentials and private-names sets. They are left out if the line shares
four consecutive letters or digits with any refused value, or contains a whole shorter
value. The comparison uses Unicode compatibility decomposition, folds case, and keeps
only letters and digits. An incomplete scan keeps `unreadable`.

Standard library only at import; repo's names, secrets and the config are imported inside
the calls that use them, so a git hook pays for them only when a gate runs.
"""

from __future__ import annotations

import os
import sys
import unicodedata
from collections import defaultdict

#: What a hand commit concludes, by the file or folder git keeps in the git dir, with the
#: command that abandons it.
IN_PROGRESS = (("MERGE_HEAD", "merge", "git merge --abort"),
               ("CHERRY_PICK_HEAD", "cherry-pick", "git cherry-pick --abort"),
               ("REVERT_HEAD", "revert", "git revert --abort"),
               ("rebase-merge", "rebase step", "git rebase --abort"),
               ("rebase-apply", "rebase step", "git rebase --abort"))

ALLOWANCE = ("add an allowance to .secrets-allow at the top of the work tree (credentials "
             "only) or to secrets-allow-private in the git dir")


#: The sets whose rule names the code fixes, none of them taken from a person's own list,
#: so a finding's rule may stand in the history as the kind of secret it found.
_FIXED_RULES = ("broad", "credentials", "notes", "personal-data", "private-names")


class _Refusal(Exception):
    """A gate that can't judge: its lines are the refusal, and `reason` the key of the
    gate's declared reason for it."""

    def __init__(self, *lines: str, reason: str):
        super().__init__(lines[0])
        self.lines = lines
        self.reason = reason


def pathspecs_off() -> dict[str, str]:
    """Each of git's four pathspec variables off, whatever the user's environment sets."""
    from moxi_repo.api import PATHSPEC_VARS

    return {name: "0" for name in PATHSPEC_VARS}


def _setup(ctx):
    """(settings, allowlist, why it reads as empty, the configured sets) for this repo,
    or `_Refusal`."""
    from moxi.config import ConfigError

    from . import judge

    try:
        settings = judge.config()
        sets = judge.configured_sets(settings)
    except ConfigError as exc:
        raise _Refusal(f"notes' config can't be read: {exc}",
                       "fix: moxi config notes", reason="config") from None
    allow, problem = judge.allowlist(ctx.root, ctx.common_dir)
    return settings, allow, problem, sets


def _judge(ctx, entries, settings, allow, sets):
    """Each path's findings, or `_Refusal` when a set or git call fails."""
    from moxi_secrets import SetUnavailable

    from . import blobs, judge

    try:
        return judge.judge(entries, ctx.git, cap=judge.max_bytes(settings), allow=allow,
                           sets=sets, keep_matches=True)
    except SetUnavailable as exc:
        raise _Refusal(f"a set notes judges with can't run: {exc}",
                       reason="set-unavailable") from None
    except blobs.GitError as exc:
        raise _Refusal(f"the files could not be judged: {exc}",
                       reason="unreadable") from None


def _lines(found, shown=None) -> list[str]:
    """One line per finding: `notes/plan.md:12 credentials/github-pat`. `shown` names a
    path by another locator, so a name that holds a credential never prints."""
    shown = shown or {}
    out = []
    for path in sorted(found):
        where = shown.get(path, path)
        for f in found[path]:
            out.append(f"  {where}:{f.line} {f.rule}" if f.line is not None
                       else f"  {where} {f.words()}")
    return out


def _name_safe(path: str, sets) -> bool:
    """Whether history can keep the path as-is after a strict scan with all sets."""
    if not path.isprintable():
        return False
    try:
        import moxi_secrets

        names = tuple(dict.fromkeys((*sets, "credentials", "private-names")))
        return not moxi_secrets.scan(path, names, path=path, strict=True)
    except Exception:  # noqa: BLE001 - a name that can't be judged is never kept
        return False


def _alphanumeric(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).casefold()
    return "".join(char for char in plain if char.isalnum())


def _four_char_runs(text: str):
    return (text[start:start + 4] for start in range(len(text) - 3))


def _shares_refused_value(line: str, found) -> bool:
    """Check the entire candidate line, including the path and the fixed words."""
    normalized = _alphanumeric(line)
    runs = set(_four_char_runs(normalized))
    for findings in found.values():
        for finding in findings:
            match = finding.matched
            if not match:
                continue
            if match in line:
                return True
            value = _alphanumeric(match)
            if 0 < len(value) < 4 and value in normalized:
                return True
            if any(run in runs for run in _four_char_runs(value)):
                return True
    return False


def _kept(found, sets) -> dict:
    """`Outcome.refuse`'s `file` and `history_line` for a refusal of the findings `found`,
    by path: the first finding as `_lines` prints them, as `<file> adds a <rule>` with
    `, and N more` for the rest, and the file when it is the only one. The name must
    clear `_name_safe` and the line must share no identifying part of a refused value."""
    first = sorted(found)[0]
    rule = found[first][0].rule
    kind = rule if rule.partition("/")[0] in _FIXED_RULES else "secret"
    more = sum(len(findings) for findings in found.values()) - 1
    line = f"{first} adds a {kind}" + (f", and {more} more" if more else "")
    if _shares_refused_value(line, found) or not _name_safe(first, sets):
        return {}
    return {"history_line": line, **({"file": first} if len(found) == 1 else {})}


def _refuse_findings(*lines, found, sets, reason="secret", keep_details=True,
                     has_unscanned=False):
    """Keep the gate's printed lines and classify an incomplete scan as unreadable."""
    from moxi_repo.api import Outcome

    from .judge import TOO_LARGE

    if has_unscanned or any(f.rule == TOO_LARGE or f.rule.endswith("/unscanned")
                            for findings in found.values() for f in findings):
        return Outcome.refuse(*lines, reason="unreadable")
    kept = _kept(found, sets) if keep_details and reason == "secret" else {}
    return Outcome.refuse(*lines, reason=reason, **kept)


def _count(found) -> str:
    n = len(found)
    return f"{n} staged file{'s' if n != 1 else ''} hold{'s' if n == 1 else ''} a secret"


# -- pre-commit ---------------------------------------------------------------------------

def _base(ctx) -> str:
    """`HEAD`'s commit, or the empty tree on an unborn branch."""
    from . import blobs

    done = ctx.git("rev-parse", "-q", "--verify", "HEAD^{commit}", timeout_s=blobs.TIMEOUT)
    head = done.stdout.strip() if done.returncode == 0 else ""
    if head:
        return head
    return os.fsdecode(blobs.run(ctx.git, "hash-object", "-t", "tree", "--stdin",
                                 stdin_data=b"")).strip()


def _staged(ctx, base: str):
    from . import blobs

    return blobs.parse_raw(blobs.run(ctx.git, "diff-index", "--cached", "--raw", "-z",
                                     "--no-renames", base))


def _concluding(ctx):
    """(what the commit concludes, its abort command), or None for a plain commit."""
    git_dir = ctx.git_dir
    if not git_dir:
        return None
    for name, what, abort in IN_PROGRESS:
        if os.path.exists(os.path.join(git_dir, name)):
            return what, abort
    return None


def pre_commit(ctx):
    """The pre-commit gate (see the module's text). Returns a `moxi_repo` `Outcome`."""
    from moxi_repo.api import Outcome

    from . import blobs

    try:
        settings, allow, problem, sets = _setup(ctx)
        try:
            [index] = blobs.added(ctx.git, index=True, want=("files",))
        except blobs.GitError as exc:
            raise _Refusal(f"the staged files could not be read: {exc}",
                           reason="unreadable") from None
        found = _judge(ctx, list(index.files), settings, allow, sets)
        if not found:
            return Outcome.ok()
        empty = [f"notes judged with no allowances: {problem}"] if problem else []
        if ctx.committer:
            one = len(found) == 1
            them = "it" if one else "them"
            return _refuse_findings(
                f"{len(found)} file{'' if one else 's'} changed after the snapshot judged "
                f"{them} and hold{'s' if one else ''} a secret; the next snapshot judges "
                f"{them} again", *_lines(found), *empty, found=found, sets=sets)
        concluding = _concluding(ctx)
        if concluding is not None:
            what, abort = concluding
            return _refuse_findings(
                f"{_count(found)}, and this commit concludes a {what}: leaving a file out "
                "would drop the change it brings in", *_lines(found), *empty,
                f"fix: take the secret out of the file or {ALLOWANCE}, git add it and "
                f"commit again; or {abort}", found=found, sets=sets)
        if settings["action"] == "redact":
            return _refuse_findings(
                f"{_count(found)} the clean filter did not redact", *_lines(found), *empty,
                "fix: git add the file again so the filter redacts it, or remove the "
                f"secret, or {ALLOWANCE}", found=found, sets=sets)
        try:
            # The leave-out's own read: each file's status, and the deletions it holds.
            base = _base(ctx)
            entries = _staged(ctx, base)
        except blobs.GitError as exc:
            raise _Refusal(f"the staged files could not be read: {exc}",
                           reason="unreadable") from None
        return _leave_out(ctx, base, entries, found, problem, sets)
    except _Refusal as exc:
        return Outcome.refuse(*exc.lines, reason=exc.reason)


def _unstage_args(paths) -> tuple[tuple[str, ...], bytes]:
    from moxi_repo.api import literal_pathspec

    data = b"\0".join(os.fsencode(literal_pathspec(p)) for p in paths)
    return ("reset", "-q", "--pathspec-from-file=-", "--pathspec-file-nul"), data


def _index_git(ctx, *args, stdin_data=None):
    """git in the git hook's own index, every pathspec read literally."""
    from moxi_repo.api import git

    from . import blobs

    return blobs.run(lambda *a, **kw: git(ctx.root, *a, clean_env=False,
                                          extra_env=pathspecs_off(), **kw),
                     *args, stdin_data=stdin_data)


def _leave_out(ctx, base, entries, found, problem, sets):
    from moxi_repo.api import Outcome

    from . import blobs, judge

    by_path = {e.path: e for e in entries}
    out = sorted(found)
    added = any(by_path[p].status == "A" for p in out)
    held = sorted(e.path for e in entries if e.status == "D" and e.path not in found) \
        if added else []
    reset = out + held
    if set(reset) >= set(by_path):
        return _refuse_findings("every staged file holds a secret; nothing left to commit",
                                *_lines(found),
                                *([f"notes judged with no allowances: {problem}"]
                                  if problem else []),
                                f"fix: remove the secret or {ALLOWANCE}, then commit again",
                                found=found, sets=sets)
    args, data = _unstage_args(reset)
    try:
        _index_git(ctx, *args, stdin_data=data)
        after = blobs.parse_raw(_index_git(ctx, "diff-index", "--cached", "--raw", "-z",
                                           "--no-renames", base))
    except blobs.GitError as exc:
        return _refuse_findings(f"{_count(found)} and could not be left out: {exc}",
                                *_lines(found), "nothing was committed", found=found,
                                sets=sets, reason="leave-out")
    still = {e.path for e in after}
    stuck = [p for p in reset if p in still]
    if stuck:
        return _refuse_findings(f"{_count(found)} and could not be left out; nothing was "
                                "committed", *(f"  {p} is still staged" for p in stuck),
                                found=found, sets=sets, reason="leave-out")
    if not still:
        return _refuse_findings("every staged file holds a secret; nothing left to commit",
                                *_lines(found), found=found, sets=sets)
    say = sys.stderr.write
    if problem:
        say(f"notes: judged with no allowances: {problem}\n")
    for path in out:
        say(f"notes: left out {path} ({judge.words(found[path])}); remove it or add an "
            "allowance\n")
    for path in held:
        say(f"notes: held back the deletion of {path}, since an added file was left out\n")
    sys.stderr.flush()
    return Outcome.ok()


# -- pre-push -----------------------------------------------------------------------------

def _update_repo() -> str:
    """The command that updates moxi-repo in the environment this gate runs in."""
    from pathlib import Path

    if (Path(sys.prefix) / "uv-receipt.toml").is_file():
        return "uv tool upgrade moxi"
    return f"{sys.executable} -m pip install --upgrade moxi-repo"


def _pushed(ctx):
    """(the ids of every commit the push address lacks, for each ref the push updates,
    that address), read through repo's reader; a delete adds none."""
    from moxi_repo import api

    from . import blobs

    if not hasattr(api, "in_parts"):
        raise _Refusal("notes' push gate needs a newer moxi-repo, one that asks the push "
                       "address what it has", f"fix: {_update_repo()}",
                       reason="repo-too-old")
    if not hasattr(api, "scan_push"):
        raise _Refusal("notes' push gate needs a newer moxi-repo with the shared push scan",
                       f"fix: {_update_repo()}", reason="repo-too-old")
    url = ctx.args[1] if len(ctx.args) > 1 else ""
    try:
        found = blobs.added(ctx.git, remote=ctx.args[0] if ctx.args else "",
                            updates=ctx.updates, url=url or None, want=())
    except blobs.GitError as exc:
        if exc.fix:
            said = str(exc).rstrip(".")  # git's own reason may end in a full stop
            raise _Refusal(f"{said}. Push again once it answers", f"fix: {exc.fix} shows "
                           "what git says; if your key has a passphrase, load it into "
                           "ssh-agent", reason="no-answer") from None
        raise _Refusal(f"the commits to push could not be read: {exc}",
                       reason="unreadable") from None
    return [batch.commit for batch in found], url


def pre_push(ctx):
    """The push gate (see the module's text). Returns a `moxi_repo` `Outcome`."""
    from moxi_repo.api import Outcome

    try:
        settings, allow, problem, sets = _setup(ctx)
        ids, url = _pushed(ctx)
        if not ids:
            return Outcome.ok()
        public_remote = False
        if "private-names" not in sets:
            from moxi_repo import api as _repo_api

            if url and _repo_api.reads_anonymously(url):
                public_remote = True
        found, names, texts, shown, has_unscanned = _judge_pushed(
            ctx, ids, url, settings, allow, sets, public_remote)
        if not found and not names and not texts:
            return Outcome.ok()
        public_lines: list[str] = []
        if public_remote and (
                any(f.rule.startswith("private-names/") for found_list in found.values()
                    for f in found_list)
                or any("private-names/" in line for line in names)):
            public_lines.append(
                "the remote reads without credentials, so private names are checked "
                "here whatever sets says")
        n = len(found) + len(names) + len(texts)
        paths = "the path @author"
        if texts:
            paths = ("the path @author, a message's @message and a new file name's "
                     "@path")
        return _refuse_findings(
            f"the push would carry a secret ({n} finding{'s' if n != 1 else ''}); nothing "
            "was pushed", *_lines(found, shown), *names, *texts, *public_lines,
            *([f"notes judged with no allowances: {problem}"] if problem else []),
            f"fix: rewrite the commits that carry it, or {ALLOWANCE} (an author or "
            f"committer's allowance takes {paths}), then push again", found=found,
            sets=sets, has_unscanned=has_unscanned,
            keep_details=bool(found) and not names and not texts)
    except _Refusal as exc:
        return Outcome.refuse(*exc.lines, reason=exc.reason)


def _judge_pushed(ctx, ids, url, settings, allow, sets, public_remote):
    """(findings by path, identity lines, message and name lines, the locator each name
    with a credential prints as, whether a scan was incomplete) for the pushed commits."""
    from moxi_repo.api import BlobReadError, ScanPlace, in_parts, scan_push
    from moxi_secrets import Allowlist, SetUnavailable

    from . import blobs, judge

    name_allow, name_sets = allow, sets
    if public_remote:
        name_allow, name_sets = Allowlist(), ("private-names",)

    def scan(text, place):
        if place is ScanPlace.MESSAGE or place is ScanPlace.NAME:
            return judge.push_matches(text, place, allow, ("credentials",))
        hits, incomplete = judge.push_matches(text, place, allow, sets)
        if public_remote:
            extra, extra_incomplete = judge.push_matches(text, place, name_allow, name_sets)
            hits.extend(extra)
            incomplete |= extra_incomplete
        return hits, incomplete

    cap = judge.max_bytes(settings)
    address = url or (ctx.args[0] if ctx.args else "")
    parts = tuple(in_parts(ids, address, say=lambda _: None))
    try:
        to = blobs.log_encoding(ctx.git)
        with blobs.commit_reader(ctx.git) as git:
            try:
                scanned = scan_push(git, ids, address, scan, max_bytes=cap)
            except BlobReadError as exc:
                raise _Refusal(f"the files could not be judged: {exc}",
                               reason="unreadable") from None
        names, incomplete = _push_identities(ctx.git, parts, to, name_allow, name_sets)
    except blobs.GitError as exc:
        raise _Refusal(f"the commits to push could not be read: {exc}",
                       reason="unreadable") from None
    except SetUnavailable as exc:
        raise _Refusal(f"a set notes judges with can't run: {exc}",
                       reason="set-unavailable") from None
    found, texts, shown = _push_findings(scanned, parts, cap, public_remote=public_remote)
    return found, names, texts, shown, scanned.incomplete or incomplete


def _push_identities(git, parts, to, allow, sets):
    from moxi_repo.api import identity

    from . import blobs, judge

    names = []
    incomplete = False
    for part in parts:
        for batch in blobs.added(git, commits=part, want=("headers",), to=to):
            for who in ("author", "committer"):
                for finding in judge.scan_names(identity(batch, who), allow, sets=sets):
                    names.append(f"  {who} of {batch.commit[:12]}: {finding.rule}")
                    incomplete |= finding.rule.endswith("/unscanned")
    return names, incomplete


def _push_findings(scanned, parts, cap, *, public_remote):
    """Group the results by path in each part's configured-set then public-scan order."""
    from . import judge

    files = defaultdict(list)
    public = defaultdict(list)
    texts = []
    shown = {}
    for item in scanned.findings:
        finding = judge.of_hit(item.hit, matched=item.matched)
        if item.kind == "file":
            target = public if public_remote and item.hit.set == "private-names" else files
            target[item.commit].append((item.path, finding))
        else:
            texts.append(f"  {item.place}: {finding.rule}")
            if item.kind == "name":
                shown.setdefault(item.path, item.place)
    for item in scanned.oversized:
        entry = (item.path, judge.too_large(item.size_bytes, cap))
        files[item.commit].append(entry)
        if public_remote:
            public[item.commit].append(entry)
    found = {}
    for part in parts:
        for pass_findings in (files, public):
            for commit in part:
                for path, finding in pass_findings.get(commit, ()):
                    found.setdefault(path, []).append(finding)
    return found, texts, shown


__all__ = ["pre_commit", "pre_push", "pathspecs_off", "IN_PROGRESS"]
