"""The global text Grok reads from its own file and Claude's."""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from moxi_loadout import borrowed, globalfile
from moxi_loadout import harness as hz
from moxi_loadout.planner import ERROR, FINE, GLOBAL_KIND, OWNER, Plan, Row, Want

# The first run as long as the opener either closes the span or invalidates it.
_CODE_SPAN = re.compile(r"(?<![`\w\\])(`+)(?!`)(?:(?!(?<!`)\1(?!`)).)*(?<!`)\1(?![`\w])")
_FENCE_CLOSE = re.compile(r" {0,3}(`{3,}|~{3,})\s*")
_FENCE_OPEN = re.compile(r"^( {0,3})(`{3,}(?=[^`]*$)|~{3,})")
_IMPORT = re.compile(r"""(?<![\w@\\])@((?:\\ |[^\s\\'"`])+)(?=\s|$)""")


def claude_file() -> Path | None:
    """The account's Claude file Grok reads, independent of Claude's configured home."""
    return borrowed.source_file("grok", "global")


def _read(path: Path | None) -> str | None:
    """Read the text without a BOM. None means an existing file couldn't be read."""
    if path is None:
        return ""
    try:
        return path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeDecodeError):
        return None


def _pattern(part: str) -> re.Pattern | None:
    """Match complete occurrences made up of whole lines."""
    part = globalfile.assemble([part])
    return re.compile(rf"^{re.escape(part)}$", re.MULTILINE) if part else None


def _count(text: str, part: str) -> int:
    found = _pattern(part)
    return len(found.findall(text)) if found else 0


def _fence_end(lines: list[str], start: int) -> int | None:
    """Find the closing fence before any nonblank line loses the opener's indent."""
    opening = _FENCE_OPEN.match(lines[start])
    if opening:
        indent, marker = opening.groups()
        for end in range(start + 1, len(lines)):
            line = lines[end]
            if line.strip() and not line.startswith(indent):
                break
            closing = _FENCE_CLOSE.fullmatch(line)
            if closing and closing[1].startswith(marker):
                return end
    return None


def _has_import(text: str, import_dir: Path) -> bool:
    """Find an existing file import outside same-line code spans and closed fences."""
    lines = text.splitlines()
    position = 0
    while position < len(lines):
        end = _fence_end(lines, position)
        if end is not None:
            position = end + 1
            continue
        # Stray backticks end an import token without adding escaped spaces to paths.
        prose = _CODE_SPAN.sub(" ", lines[position]).replace("`", "\t")
        position += 1
        for match in _IMPORT.finditer(prose):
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
    claude_text: str | None
    grok: Path
    grok_text: str | None
    claude_part: Path
    grok_part: Path

    @property
    def borrows(self) -> bool:
        return bool(_count(self.claude_text or "", self.shared))

    def row(self, base: Row, *, import_dir: Path, if_absent: bool) -> Row:
        """Keep placement problems and describe the instructions Grok actually reads."""
        claude_text, grok_text = self.claude_text or "", self.grok_text or ""
        in_claude = _count(claude_text, self.shared)
        in_grok = _count(grok_text, self.shared)
        copies = in_claude + in_grok
        unreadable = [
            f"loadout can't read {path} as UTF-8"
            for path, body in ((self.claude, self.claude_text), (self.grok, self.grok_text))
            if body is None
        ]
        missing = bool(self.shared.strip() and not copies and not unreadable)
        if missing:
            detail = ["Grok gets none of the shared text"]
        elif in_claude:
            detail = [f"reads the shared text in {self.claude}"]
        else:
            detail = []
        reasons = list(unreadable)
        if copies > 1:
            reasons.append(f"Grok reads {copies} copies of the shared text")
        shared = _pattern(self.shared)
        claude_extra = shared.sub("", claude_text, count=1) if shared else claude_text
        if _count(claude_extra, _read(self.claude_part) or ""):
            reasons.append(f"it also reads {self.claude_part}")
        elif shared and self.claude and globalfile.generated_with(claude_text, self.claude_part) \
                and globalfile.generated_state(self.claude) == "ok" \
                and shared.sub("", claude_text.partition("\n")[2], count=1).strip():
            reasons.append(f"it also reads an earlier copy of {self.claude_part}")
        part = _read(self.grok_part) or ""
        own_part = bool(_count(grok_text, part))
        if part.strip() and not own_part and not _count(claude_text, part):
            reasons.append(f"it skips {self.grok_part}")
        if claude_text and self.claude is not None and _edited(self.claude):
            reasons.append(f"{self.claude} was edited by hand")
        has_import = _has_import(self.shared, import_dir)
        if has_import:
            reasons.append("only Claude follows @ imports in global.md")
        if base.state not in FINE:
            if base.state == "modified" and base.replaceable and "global:global@grok" not in base.reason:
                detail.append("run moxi loadout install --replace global:global@grok to replace the edit")
            return replace(base, reason=". ".join(filter(None, [base.reason, *detail, *reasons])))
        mendable = (
            bool(reasons) and self.claude is not None and not missing and not has_import
            and self.grok_text is not None and in_grok <= 1
            and (not if_absent or not os.path.lexists(self.grok)
                 or ((in_grok == 1 or not self.shared.strip()) and (own_part or not part.strip())))
        )
        state, code = ("missing", ERROR) if missing else ("partly", 0) if reasons else ("ok", 0)
        if mendable:
            reasons.append("To stop borrowing, set agents = false under [compat.claude] "
                           "in Grok's config.toml or set GROK_CLAUDE_AGENTS_ENABLED=false, "
                           "then run moxi loadout install")
        reason = ". ".join(dict.fromkeys(filter(None, [*detail, *reasons, base.reason])))
        return replace(base, state=state, reason=reason,
                       target=str(self.claude if in_claude else self.grok), code=code,
                       mendable=mendable)


def _edited(path: Path) -> bool:
    from moxi import place

    if globalfile.is_generated(path) and globalfile.generated_state(path) == "modified":
        return True
    return any(str(p.path) == place.target_key(path) and p.state == "modified"
               for p in place.status(OWNER))


def reading(source: str | os.PathLike) -> Reading:
    claude, grok = claude_file(), hz.global_file("grok")
    same = claude is not None and os.path.normcase(os.path.realpath(claude)) == (
        os.path.normcase(os.path.realpath(grok)))
    return Reading(_read(Path(source)) or "", claude, _read(claude), grok,
                   "" if same else _read(grok),
                   globalfile.part_path(source, "claude"), globalfile.part_path(source, "grok"))


def hold_placement(plan: Plan, *, replace_edited: Callable[[Want], bool] | None = None) -> None:
    """With the shared text already in Claude's file, Grok needs no new placement."""
    want = next((w for w in plan.wants if w.kind == GLOBAL_KIND and w.harness == "grok"), None)
    if want is None or want.state is not None or want.item is None:
        return
    current = reading(plan.manifest.global_file)
    if not current.borrows or (want.generated and want.generated[2] == "modified"):
        return
    if want.edited_placement and not (replace_edited and replace_edited(want)):
        return
    want.borrowed_global = current.claude
    want.item = want.generated = None
