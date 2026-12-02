"""Write `src/moxi/_cldr.py`, the CLDR tables `moxi.times` reads, from a CLDR release and
an IANA tz release.

    python packages/moxi/tools/cldr.py 49.0.0 2026f            # fetch the releases' files
    python packages/moxi/tools/cldr.py 49.0.0 2026f --from DIR # read windowsZones.json,
                                                               # timeData.json,
                                                               # timezone.json and
                                                               # backward from DIR

The first release is a tag of the `cldr-json` repository, the second a tz database release
(its `backward` file, the old names IANA keeps as links). The tables:

- `WINDOWS_ZONES`: each Windows zone name to its IANA name, from `windowsZones`'s rows for
  territory `001` (the zone a Windows name stands for when no country is known). CLDR
  writes its own ids there, often an old name IANA keeps only as a link
  (`Asia/Calcutta`), and a tz database may leave the links out (some Linux systems ship
  them in a separate package), so the table holds the IANA name `timezone.json` gives for
  the id (`Asia/Kolkata`).
- `ZONE_OTHER_NAMES`: for a name in `WINDOWS_ZONES`, the other names of the same zone, in
  the order a reader tries them when the first doesn't load: CLDR's id (the zone itself
  in a tz database older than the rename), then, for a name `backward` lists as a link,
  the zone it links to (`Atlantic/Reykjavik` to `Africa/Abidjan`).
- `TWELVE_HOUR_REGIONS`: the regions whose preferred hour cycle in `timeData` is `h`,
  a 12-hour clock; and `LOCALE_HOURS`, the `<language>-<region>` rows `timeData` gives
  their own cycle (`fr-CA` prefers `H` while `CA` prefers `h`), each `"12-hour"` or
  `"24-hour"`.

The file's header names the release. To take a newer release, run the tool again with its
tag.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import tarfile
import urllib.request
from pathlib import Path

TARGET = Path(__file__).resolve().parents[1] / "src" / "moxi" / "_cldr.py"
URL = "https://raw.githubusercontent.com/unicode-org/cldr-json/{tag}/cldr-json/{path}.json"
#: Each CLDR file the tool reads, to its path in the `cldr-json` tree.
FILES = {"windowsZones": "cldr-core/supplemental/windowsZones",
         "timeData": "cldr-core/supplemental/timeData",
         "timezone": "cldr-bcp47/bcp47/timezone"}
TZ_URL = "https://data.iana.org/time-zones/releases/tzdata{release}.tar.gz"


def fetched(tag: str, name: str) -> dict:
    with urllib.request.urlopen(URL.format(tag=tag, path=FILES[name]),
                                timeout=30) as response:
        return json.load(response)


def fetched_backward(release: str) -> str:
    """The `backward` file of tz release `release`."""
    with urllib.request.urlopen(TZ_URL.format(release=release), timeout=30) as response:
        data = response.read()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive_fh:
        member = archive_fh.extractfile("backward")
        if member is None:
            raise SystemExit(f"tzdata{release}.tar.gz holds no backward file")
        return member.read().decode("utf-8")


def links(backward: str) -> dict:
    """Each link name in a tz `backward` file to the zone it finally links to."""
    found = {}
    for line in backward.splitlines():
        fields = line.split("#", 1)[0].split()
        if len(fields) >= 3 and fields[0] == "Link":
            found[fields[2]] = fields[1]
    for name, target in found.items():
        seen = {name}
        while target in found and target not in seen:
            seen.add(target)
            target = found[target]
        found[name] = target
    return found


def iana_names(windows: dict, aliases: dict, backward: str) -> tuple[dict, dict]:
    """`windows` (each Windows zone to CLDR's id) with each id replaced by its IANA name,
    and each IANA name's other names (module doc), from `timezone.json`'s parsed JSON and
    a `backward` file's text."""
    canonical = {}
    for entry in aliases["keyword"]["u"]["tz"].values():
        if isinstance(entry, dict) and "_alias" in entry:
            ids = entry["_alias"].split()
            for each in ids:
                canonical[each] = entry.get("_iana", ids[0])
    linked = links(backward)
    named, others = {}, {}
    for windows_name, cldr_id in windows.items():
        name = canonical.get(cldr_id, cldr_id)
        named[windows_name] = name
        more = [cldr_id] if cldr_id != name else []
        more += [linked[each] for each in (name, *more) if each in linked]
        more = [each for each in dict.fromkeys(more) if each != name]
        if more:
            others[name] = more
    return named, dict(sorted(others.items()))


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


def source(tag: str, version: str, release: str, windows: dict, others: dict,
           regions: list, locales: dict) -> str:
    lines = [f'"""CLDR tables, written by `tools/cldr.py` from CLDR {version} '
             f"(cldr-json {tag}) and tz {release}.",
             "",
             "Don't edit by hand: run the tool with newer releases.",
             '"""',
             "",
             "#: Each Windows zone name to the IANA name it stands for (territory 001).",
             "WINDOWS_ZONES = {"]
    lines += [f"    {_q(name)}: {_q(iana)}," for name, iana in windows.items()]
    lines += ["}", "", "#: A name in `WINDOWS_ZONES` to the other names of its zone, tried in "
              "order", "#: when it doesn't load: CLDR's id, then the zone a link names.",
              "ZONE_OTHER_NAMES = {"]
    lines += [f"    {_q(name)}: ({', '.join(_q(each) for each in more)}"
              f"{',' if len(more) == 1 else ''}),"
              for name, more in others.items()]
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
    parser.add_argument("release", help="a tz database release, such as 2026f")
    parser.add_argument("--from", dest="from_dir", type=Path,
                        help="read the three JSON files and backward from this folder")
    args = parser.parse_args(argv)
    parsed = {}
    for name in FILES:
        if args.from_dir is None:
            parsed[name] = fetched(args.tag, name)
        else:
            parsed[name] = json.loads((args.from_dir / f"{name}.json").read_text("utf-8"))
    if args.from_dir is None:
        backward = fetched_backward(args.release)
    else:
        backward = (args.from_dir / "backward").read_text("utf-8")
    version = parsed["timeData"]["supplemental"]["version"]["_cldrVersion"]
    windows, regions, locales = tables(parsed["windowsZones"], parsed["timeData"])
    windows, others = iana_names(windows, parsed["timezone"], backward)
    TARGET.write_text(source(args.tag, version, args.release, windows, others, regions,
                             locales), encoding="utf-8")
    print(f"wrote {TARGET}: {len(windows)} Windows zones ({len(others)} with other "
          f"names), {len(regions)} 12-hour regions, {len(locales)} locales")
    return 0


if __name__ == "__main__":
    sys.exit(main())
