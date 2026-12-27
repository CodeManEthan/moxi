"""The global text Grok reads from its own file and Claude's."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, replace
from pathlib import Path

from moxi_loadout import borrowed, globalfile
from moxi_loadout import harness as hz
from moxi_loadout.planner import ERROR, FINE, GLOBAL_KIND, OWNER, Plan, Row, _global_items

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_IMPORT = re.compile(r"""^@((?:\\ |[^\s\\'"`])+)(?=\s|$)""")


def claude_file() -> Path | None:
    """The account's Claude file Grok reads, independent of Claude's configured home."""
    rule = borrowed.enabled("grok", "global")
    if rule is None:
        return None
    return hz._home(None) / rule.owner_dir.removeprefix("~/") / "CLAUDE.md"


def _read(path: Path | None) -> str:
    if path is None:
        return ""
    try:
        return globalfile.read(path)
    except (OSError, UnicodeDecodeError):
        return ""


def _pattern(part: str) -> re.Pattern | None:
    """Match complete occurrences made up of whole lines."""
    part = globalfile.assemble([part])
    return re.compile(rf"^{re.escape(part)}$", re.MULTILINE) if part else None


def _count(text: str, part: str) -> int:
    found = _pattern(part)
    return len(found.findall(text)) if found else 0


def _has_import(text: str, import_dir: Path) -> bool:
    """Find a line that starts with a Claude import and points to a file."""
    fence = ""
    for line in text.splitlines():
        marker = _FENCE.match(line)
        if marker:
            start, rest = marker.groups()
            if not fence:
                fence = start
            elif start.startswith(fence) and not rest.strip():
                fence = ""
            continue
        if fence or (match := _IMPORT.match(line)) is None:
            continue
        spelling = match[1].replace("\\ ", " ")
        path = hz._home(None) / spelling[2:] if spelling.startswith("~/") else import_dir / spelling
        try:
            if path.is_file():
                return True
        except OSError:
            continue
    return False


@dataclass(frozen=True)
class Reading:
    """The shared and harness-specific text that reaches Grok in its current files."""

    shared: str
    claude: Path | None
    claude_text: str
    grok: Path
    grok_text: str
    claude_part: Path
    grok_part: Path

    @property
    def borrows(self) -> bool:
        return bool(_count(self.claude_text, self.shared))

    def row(self, base: Row, *, import_dir: Path, pending: Row | None = None) -> Row:
        """Describe what reaches Grok, keeping a write refusal or an outstanding removal."""
        from moxi import place

        if base.state in ("bad-source", "blocked", "would-commit"):
            return base
        copies = _count(self.claude_text, self.shared) + _count(self.grok_text, self.shared)
        if self.shared.strip() and not copies:
            reason = "Grok gets none of the shared text"
            if base.reason:
                reason += f". {base.reason}"
            return replace(base, state="missing", reason=reason, code=ERROR)
        reasons = []
        if copies > 1:
            reasons.append(f"Grok reads {copies} copies of the shared text")
        shared = _pattern(self.shared)
        claude_extra = shared.sub("", self.claude_text, count=1) if shared else self.claude_text
        if _count(claude_extra, _read(self.claude_part)):
            reasons.append(f"it also reads {self.claude_part}")
        elif shared and self.claude and globalfile.generated_with(self.claude_text, self.claude_part) \
                and globalfile.generated_state(self.claude) == "ok" \
                and shared.sub("", self.claude_text.partition("\n")[2], count=1).strip():
            reasons.append(f"it also reads an earlier copy of {self.claude_part}")
        if os.path.lexists(self.grok_part) and self.borrows:
            part = _read(self.grok_part)
            if not _count(self.claude_text, part) and not _count(self.grok_text, part):
                reasons.append(f"it skips {self.grok_part}")
        mendable = self.claude is not None and bool(reasons)
        paths = [path for path in (self.claude, self.grok) if path is not None]
        edited = {place.target_key(path) for path in paths
                  if globalfile.is_generated(path)
                  and globalfile.generated_state(path) == "modified"}
        edited.update(str(p.path) for p in place.status(OWNER) if p.state == "modified")
        for path in paths:
            if place.target_key(path) in edited and _read(path):
                reasons.append(f"{path} was edited by hand")
                mendable = mendable or path == self.claude
        if base.state == "modified" and base.reason and not reasons:
            reasons.append(base.reason)
        if pending is not None:
            reasons.append(pending.reason or "install removes the old Grok placement")
        if self.borrows:
            reasons.insert(0, f"reads the shared text in {self.claude}")
        if pending is not None:
            return replace(pending, reason=". ".join(reasons))
        if base.state not in FINE and not self.borrows and not reasons:
            return base
        has_import = _has_import(self.shared, import_dir)
        if has_import:
            reasons.append("only Claude follows @ imports in global.md")
        state = "partly" if reasons and (not self.borrows or len(reasons) > 1) else "ok"
        if mendable:
            reasons.append("To stop borrowing, set agents = false under [compat.claude] "
                           "in Grok's config.toml or set GROK_CLAUDE_AGENTS_ENABLED=false, "
                           "then run moxi loadout install")
        return replace(base, state=state, reason=". ".join(reasons) or base.reason,
                       target=str(self.claude if self.borrows else self.grok), code=0,
                       mendable=mendable and not has_import)


def reading(source: str | os.PathLike) -> Reading:
    claude, grok = claude_file(), hz.global_file("grok")
    same = claude is not None and os.path.normcase(os.path.realpath(claude)) == (
        os.path.normcase(os.path.realpath(grok)))
    return Reading(_read(Path(source)), claude, _read(claude), grok, "" if same else _read(grok),
                   globalfile.part_path(source, "claude"), globalfile.part_path(source, "grok"))


def hold_placement(plan: Plan) -> None:
    """With the shared text already in Claude's file, Grok needs no new placement."""
    from moxi import place

    want = next((w for w in plan.wants if w.kind == GLOBAL_KIND and w.harness == "grok"), None)
    if want is None or want.state is not None or want.item is None:
        return
    current = reading(plan.manifest.global_file)
    if not current.borrows or (want.generated and want.generated[2] == "modified"):
        return
    target = place.target_key(current.grok)
    if any(str(p.path) == target and p.state == "modified" for p in place.status(OWNER)):
        want.carried = _global_items(plan, "grok", None, current.grok)
    want.borrowed_global = current.claude
    want.item = want.generated = None
