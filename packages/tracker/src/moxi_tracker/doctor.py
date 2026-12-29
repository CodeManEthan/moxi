"""The Tracker store's cross-platform permission check."""

import sys
from pathlib import Path

from moxi.doctor import Row

from .store import privacy_issue, store_path


def rows() -> list[Row]:
    path = store_path()
    if problem := privacy_issue(path):
        return [Row("tracker", "store privacy", "fail", f"{problem}: not private",
                    problem="Tracker cannot verify owner-only access to its store",
                    fix_words="Limit access to your account, then run moxi doctor tracker again",
                    fix_command=_fix_command(problem, is_dir=problem == path.parent))]
    detail = "private" if path.is_file() else "not created yet"
    return [Row("tracker", "store privacy", "ok", f"{path}: {detail}")]


def _fix_command(path: Path, *, is_dir: bool) -> list[str]:
    if sys.platform != "win32":
        return ["chmod", "700" if is_dir else "600", str(path)]
    literal = "".join(c * 2 if c in "'\u2018\u2019\u201a\u201b" else c for c in str(path))
    inherit = "OICI" if is_dir else ""
    script = (
        f"$path = '{literal}'; "
        "$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value; "
        "$item = Get-Item -LiteralPath $path -ErrorAction Stop; "
        "$access = [System.Security.AccessControl.AccessControlSections]::Access; "
        "$acl = $item.GetAccessControl($access); "
        f"$acl.SetSecurityDescriptorSddlForm(('D:P(A;{inherit};FA;;;' + $sid + ')'), $access); "
        "$item.SetAccessControl($acl)"
    )
    return ["powershell.exe", "-NoProfile", "-Command", script]
