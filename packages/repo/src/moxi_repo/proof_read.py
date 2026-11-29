"""Read the local proof of commits in a revision range."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

from moxi_repo.gitrun import git
from moxi_repo.run import quote_arg


@dataclass(frozen=True)
class CommitProof:
    commit: str
    proved: bool
    how: str
    of: tuple[str, ...]
    fix: str

    def as_dict(self) -> dict:
        return {"commit": self.commit, "proved": self.proved, "how": self.how,
                "of": list(self.of), "fix": self.fix}


@dataclass(frozen=True)
class Proof:
    present: bool
    problem: str | None
    commits: tuple[CommitProof, ...]

    @property
    def unproved(self) -> tuple[CommitProof, ...]:
        return tuple(commit for commit in self.commits if not commit.proved)

    def as_dict(self) -> dict:
        return {"present": self.present, "problem": self.problem,
                "commits": [commit.as_dict() for commit in self.commits]}


def _done(top, *args: str) -> str:
    result = git(top, *args)
    if result.returncode != 0:
        why = (result.stderr.strip().splitlines() or [f"git {args[0]} failed"])[-1]
        raise RuntimeError(why)
    return result.stdout


def _commits(top, range_: str) -> list[str]:
    if not range_.strip():
        raise ValueError("a revision range is not empty")
    if ".." not in range_:
        result = git(top, "rev-parse", "--verify", "--end-of-options",
                     f"{range_}^{{commit}}")
        if result.returncode != 0 or not result.stdout.strip():
            why = (result.stderr.strip().splitlines() or [f"bad revision {range_}"])[-1]
            raise ValueError(f"{range_}: {why}")
        return [result.stdout.strip()]
    result = git(top, "rev-list", "--reverse", "--topo-order", "--end-of-options", range_)
    if result.returncode != 0:
        why = (result.stderr.strip().splitlines() or [f"bad revision range {range_}"])[-1]
        raise ValueError(f"{range_}: {why}")
    return result.stdout.split()


def _parents(top, commit: str) -> list[str]:
    return _done(top, "rev-list", "--parents", "-n", "1", commit).split()[1:]


def _tree(top, commit: str) -> str:
    return _done(top, "rev-parse", f"{commit}^{{tree}}").strip()


def _clean_merge(top, commit: str, parents: list[str]) -> bool:
    if len(parents) != 2:
        return False
    made = git(top, "merge-tree", "--write-tree", parents[0], parents[1])
    if made.returncode != 0:
        return False
    return bool(made.stdout.splitlines()) and made.stdout.splitlines()[0].strip() == _tree(
        top, commit)


_CHERRY = re.compile(r"^\(cherry picked from commit ([0-9a-fA-F]+)\)$", re.MULTILINE)
_REVERT = re.compile(r"^This reverts commit ([0-9a-fA-F]+)\.$", re.MULTILINE)


def _named(top, text: str, pattern: re.Pattern[str]) -> str | None:
    found = pattern.search(text)
    if found is None:
        return None
    result = git(top, "rev-parse", "--verify", "--end-of-options",
                 f"{found.group(1)}^{{commit}}")
    return result.stdout.strip() if result.returncode == 0 else None


def _fix(top: str | os.PathLike, commit: str, *, tip: bool, base: str | None) -> str:
    rules = f"moxi repo rules {quote_arg(top)}"
    amend = f"{rules}\ngit commit --amend with the Commit-Check line it prints"
    if tip:
        return amend
    rebase = f"git rebase -i {base}" if base else "git rebase -i --root"
    return (f"{rebase} and mark commit {commit} edit\nAt each edit:\n{amend}\n"
            "git rebase --continue\nAt a conflict stop, resolve and stage the files, run "
            f"{rules}, git commit with the line, then git rebase --continue")


def read(top: str | os.PathLike, range_: str, *, present: bool, problem: str | None
         ) -> Proof:
    """Read proof for ``range_`` in ``top`` after registration has been checked."""
    if not present:
        return Proof(present=False, problem=None, commits=())
    commits = _commits(top, range_)
    if problem:
        return Proof(present=True, problem=problem, commits=())

    from moxi_repo.proof_change import change_of, reverse_change_of
    from moxi_repo.proof_record import read as read_record

    record = read_record(top)
    changes: dict[str, str] = {}
    for recorded, entry in record.proved.items():
        change = entry.get("change")
        if isinstance(change, str) and change:
            changes.setdefault(change, recorded)
    first_parents = _parents(top, commits[0]) if commits else []
    base = first_parents[0] if first_parents else None
    out: list[CommitProof] = []
    for position, commit in enumerate(commits):
        entry = record.proved.get(commit)
        if entry is not None:
            how = entry.get("how") if entry.get("how") in ("line", "committer", "replay") \
                else "replay"
            named = tuple(value for value in entry.get("from", [])
                          if isinstance(value, str))
            found = CommitProof(commit=commit, proved=True, how=how, of=named, fix="")
        elif record.before(top, commit):
            found = CommitProof(commit=commit, proved=True, how="before the record",
                                of=(), fix="")
        else:
            parents = _parents(top, commit)
            change = change_of(top, commit)
            if _clean_merge(top, commit, parents):
                found = CommitProof(commit=commit, proved=True, how="merge", of=(), fix="")
            elif change and change in changes:
                found = CommitProof(commit=commit, proved=True, how="replay",
                                    of=(changes[change],), fix="")
            else:
                message = _done(top, "show", "-s", "--format=%B", commit)
                cherry = _named(top, message, _CHERRY)
                reverted = _named(top, message, _REVERT)
                if (cherry and (cherry in record.proved or record.before(top, cherry))
                        and change and change == change_of(top, cherry)):
                    found = CommitProof(commit=commit, proved=True, how="replay",
                                        of=(cherry,), fix="")
                elif (reverted and (reverted in record.proved
                                    or record.before(top, reverted))
                      and change and change == reverse_change_of(top, reverted)):
                    found = CommitProof(commit=commit, proved=True, how="revert",
                                        of=(reverted,), fix="")
                else:
                    fix = _fix(top, commit, tip=position == len(commits) - 1, base=base)
                    found = CommitProof(commit=commit, proved=False, how="unproved",
                                        of=(), fix=fix)
        out.append(found)
        if found.proved:
            found_change = change_of(top, commit)
            if found_change:
                changes.setdefault(found_change, commit)
    return Proof(present=True, problem=None, commits=tuple(out))


__all__ = ["CommitProof", "Proof", "read"]
