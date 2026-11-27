"""Write `src/moxi/_cldr.py`, the two CLDR tables `moxi.times` reads, from a CLDR release.

    python packages/moxi/tools/cldr.py 49.0.0            # fetch the release's JSON
    python packages/moxi/tools/cldr.py 49.0.0 --from DIR # read windowsZones.json and
                                                         # timeData.json from DIR

The release is a tag of the `cldr-json` repository. The tables:

- `WINDOWS_ZONES`: each Windows zone name to its IANA name, from `windowsZones`'s rows for
  territory `001` (the zone a Windows name stands for when no country is known).
- `TWELVE_HOUR_REGIONS`: the regions whose preferred hour cycle in `timeData` is `h`,
  a 12-hour clock; and `LOCALE_HOURS`, the `<language>-<region>` rows `timeData` gives
  their own cycle (`fr-CA` prefers `H` while `CA` prefers `h`), each `"12-hour"` or
  `"24-hour"`.

The file's header names the release. To take a newer release, run the tool again with its
tag.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

TARGET = Path(__file__).resolve().parents[1] / "src" / "moxi" / "_cldr.py"
URL = ("https://raw.githubusercontent.com/unicode-org/cldr-json/{tag}/cldr-json/"
       "cldr-core/supplemental/{name}.json")
FILES = ("windowsZones", "timeData")


def fetched(tag: str, name: str) -> dict:
    with urllib.request.urlopen(URL.format(tag=tag, name=name), timeout=30) as response:
        return json.load(response)


def tables(zones: dict, hours: dict) -> tuple[dict, list, dict]:
    """The Windows zone map, the 12-hour regions and the per-locale cycles, from the two
    files' parsed JSON."""
    windows = {}
    for row in zones["supplemental"]["windowsZones"]["mapTimezones"]:
        entry = row["mapZone"]
        if entry["_territory"] == "001":
            windows[entry["_other"]] = entry["_type"].split()[0]
    regions, locales = [], {}
    for key, entry in hours["supplemental"]["timeData"].items():
        twelve = entry["_preferred"] == "h"
        if re.fullmatch(r"[A-Z]{2}", key):
            if twelve:
                regions.append(key)
        elif re.fullmatch(r"[a-z]{2,3}-[A-Z]{2}", key):
            locales[key] = "12-hour" if twelve else "24-hour"
    return dict(sorted(windows.items())), sorted(regions), dict(sorted(locales.items()))


def _q(text: str) -> str:
    return json.dumps(text)


def source(tag: str, version: str, windows: dict, regions: list, locales: dict) -> str:
    lines = [f'"""Two CLDR tables, written by `tools/cldr.py` from CLDR {version} '
             f"(cldr-json {tag}).",
             "",
             "Don't edit by hand: run the tool with a newer release.",
             '"""',
             "",
             "#: Each Windows zone name to the IANA name it stands for (territory 001).",
             "WINDOWS_ZONES = {"]
    lines += [f"    {_q(name)}: {_q(iana)}," for name, iana in windows.items()]
    lines += ["}", "", "#: The regions whose preferred hour cycle is 12-hour.",
              "TWELVE_HOUR_REGIONS = frozenset({"]
    for start in range(0, len(regions), 10):
        lines.append("    " + " ".join(f"{_q(r)}," for r in regions[start:start + 10]))
    lines += ["})", "", "#: A language in a region whose cycle differs from the region's "
              "own, or is given on its own.", "LOCALE_HOURS = {"]
    lines += [f"    {_q(key)}: {_q(cycle)}," for key, cycle in locales.items()]
    lines += ["}", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("tag", help="a cldr-json release tag, such as 49.0.0")
    parser.add_argument("--from", dest="from_dir", type=Path,
                        help="read the two JSON files from this folder")
    args = parser.parse_args(argv)
    parsed = {}
    for name in FILES:
        if args.from_dir is None:
            parsed[name] = fetched(args.tag, name)
        else:
            parsed[name] = json.loads((args.from_dir / f"{name}.json").read_text("utf-8"))
    version = parsed["timeData"]["supplemental"]["version"]["_cldrVersion"]
    windows, regions, locales = tables(parsed["windowsZones"], parsed["timeData"])
    TARGET.write_text(source(args.tag, version, windows, regions, locales),
                      encoding="utf-8")
    print(f"wrote {TARGET}: {len(windows)} Windows zones, {len(regions)} 12-hour regions, "
          f"{len(locales)} locales")
    return 0


if __name__ == "__main__":
    sys.exit(main())
