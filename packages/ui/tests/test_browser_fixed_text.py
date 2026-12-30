"""`shoot_page`'s fixed text: the times of day, lengths and temp folders a page shows,
written in one form just before each take, through open shadow roots, and only when
asked for."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from moxi_ui.testing.browser import FIXED_TEMP, FixedText, fix_text, shoot_page, shot_height

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread")]

#: Each line's text and what it reads as in fixed text.
LINES = [
    ("at 9:05 PM", "at 00:00 AM"),
    ("at 12:59 AM", "at 00:00 AM"),
    ("at 21:05", "at 00:00"),
    ("at 09:05:07", "at 00:00:00"),
    ("ends at 10:42.", "ends at 00:00."),
    ("2026-12-30 21:05", "2026-12-30 00:00"),
    ("14m", "00m"),
    ("3h 05m", "00h 00m"),
    ("13h", "00h"),
    ("2d 4h", "000d 00h"),
    ("12d", "000d"),
    ("1234d", "0000d"),
    ("Rendered in 64.8 ms", "Rendered in 0000.0 ms"),
    ("Rendered in 12345.6 ms", "Rendered in 00000.0 ms"),
    ("512 ms", "0000 ms"),
    ("took 3.2 s", "took 00.0 s"),
    ("30s", "00s"),
    ("12 minutes ago", "00 minutes ago"),
    ("1 day ago", "00 day ago"),
    ("cold 4m ago", "cold 00m ago"),
    # Not well formed, or no time or length: shown as it is.
    ("<1m", "<1m"),
    ("NaN:NaN", "NaN:NaN"),
    ("2026-12-30T21:05:07", "2026-12-30T21:05:07"),
    ("at 21:05Z", "at 21:05Z"),
    ("at 21:05 UTC", "at 21:05 UTC"),
    ("at 21:05:07.5", "at 21:05:07.5"),
    ("at 21:05+05:30", "at 21:05+05:30"),
    ("at 25:10", "at 25:10"),
    ("at 10:61", "at 10:61"),
    ("at 13:05 PM", "at 13:05 PM"),
    ("1280px wide", "1280px wide"),
    ("commit 4d2a9f0", "commit 4d2a9f0"),
    ("5 m tall", "5 m tall"),
    ("v1.5s", "v1.5s"),
    ("16:9", "16:9"),
]

#: Draws each text given in a light line and in a line inside an open shadow root, and a
#: text field holding the first.
_DRAW = """(texts) => {
  document.getElementById("fixed-lines")?.remove();
  const lines = document.createElement("div");
  lines.id = "fixed-lines";
  const host = document.createElement("div");
  const shadow = host.attachShadow({ mode: "open" });
  for (const text of texts) {
    for (const where of [lines, shadow]) {
      const line = document.createElement("p");
      line.className = "line";
      line.textContent = text;
      where.append(line);
    }
  }
  const field = document.createElement("input");
  field.value = texts[0];
  lines.append(field, host);
  document.body.prepend(lines);
}"""
_READ = """() => {
  const lines = document.getElementById("fixed-lines");
  const host = lines.querySelector("div");
  return {
    light: [...lines.querySelectorAll(":scope > p.line")].map((line) => line.textContent),
    shadow: [...host.shadowRoot.querySelectorAll("p.line")].map((line) => line.textContent),
    field: lines.querySelector("input").value,
  };
}"""


def test_fixed_text_writes_times_and_lengths_in_one_form_and_leaves_faults(ui_page):
    ui_page.evaluate(_DRAW, [text for text, _ in LINES])

    changed = fix_text(ui_page, FixedText())

    read = ui_page.evaluate(_READ)
    want = [fixed for _, fixed in LINES]
    assert read["light"] == want
    assert read["shadow"] == want
    assert read["field"] == LINES[0][1]
    assert changed == 2 * sum(text != fixed for text, fixed in LINES) + 1
    # Written once, the text has no more to change.
    assert fix_text(ui_page, FixedText()) == 0


def test_the_temp_path_reads_one_path_as_given_and_resolved_with_either_slash(
        ui_page, tmp_path):
    real = tmp_path / "real"
    (real / "made").mkdir(parents=True)
    link = tmp_path / "link"
    try:
        os.symlink(real, link, target_is_directory=True)
    except OSError:
        link = real
    given = str(link)
    resolved = str(real.resolve())
    texts = [f"in {given}/made/notes.md", f"in {resolved}/made", "in " +
             resolved.replace("/", "\\") + "\\made", "in " + given.replace("\\", "/"),
             "in /elsewhere/made"]
    ui_page.evaluate(_DRAW, texts)

    fix_text(ui_page, FixedText(temp_dirs=(given,)))

    assert ui_page.evaluate(_READ)["light"] == [
        f"in {FIXED_TEMP}/made/notes.md", f"in {FIXED_TEMP}/made", f"in {FIXED_TEMP}\\made",
        f"in {FIXED_TEMP}", "in /elsewhere/made"]
    assert FixedText(temp_dirs=(given,)).paths()[0] == max(
        FixedText(temp_dirs=(given,)).paths(), key=len)


#: A made-up temp folder shorter than `FIXED_TEMP`, the same on every system: the run's own
#: folder can be longer than it (a long user or temp name), and then the text would shrink.
MADE_UP_TEMP = "/tmp/pytest-of-someone/pytest-7/test_clip0"


def test_the_temp_path_reads_one_path_of_100_characters_so_a_path_that_clips_still_clips(
        ui_page):
    assert len(FIXED_TEMP) == 100
    real = f"in {MADE_UP_TEMP}/made/notes.md"
    assert len(MADE_UP_TEMP) < len(FIXED_TEMP)
    # A box a few pixels narrower than the real path's text, so the real path clips in it.
    clipped = ui_page.evaluate("""(text) => {
      const box = document.createElement("p");
      box.id = "narrow";
      box.style.cssText = "display: inline-block; white-space: nowrap; overflow: hidden";
      box.textContent = text;
      document.body.append(box);
      box.style.width = (box.scrollWidth - 4) + "px";
      return box.scrollWidth > box.clientWidth;
    }""", real)
    assert clipped

    fix_text(ui_page, FixedText(temp_dirs=(MADE_UP_TEMP,)))

    narrow = ui_page.locator("#narrow")
    assert narrow.text_content() == f"in {FIXED_TEMP}/made/notes.md"
    assert narrow.evaluate("(box) => box.scrollWidth > box.clientWidth")


def _shoot(page, shots_dir: Path, stem: str, **options):
    shots_dir.mkdir(parents=True, exist_ok=True)
    shots, clipped = shoot_page(page, stem=stem, theme="light", shots_dir=shots_dir, kept={},
                                again=False, **options)
    return [(shots_dir / name).read_bytes() for shot in shots for name in shot["files"]]


def _two_pages(page, tmp_path, **options) -> tuple[list[bytes], list[bytes], list[str]]:
    page.set_viewport_size({"width": 390, "height": shot_height(390)})
    page.evaluate(_DRAW, ["seen at 9:05 PM", "Rendered in 64.8 ms", f"in {tmp_path}/a"])
    first = _shoot(page, tmp_path / "first", "one", **options)
    page.evaluate(_DRAW, ["seen at 10:42 AM", "Rendered in 1234.5 ms",
                          f"in {tmp_path}/a"])
    second = _shoot(page, tmp_path / "second", "two", **options)
    return first, second, page.evaluate(_READ)["light"]


def test_without_fixed_text_a_page_is_shot_as_it_is(ui_page, tmp_path):
    first, second, read = _two_pages(ui_page, tmp_path)

    assert first != second
    assert read == ["seen at 10:42 AM", "Rendered in 1234.5 ms", f"in {tmp_path}/a"]


def test_with_fixed_text_two_drawings_of_other_times_shoot_the_same_bytes(ui_page, tmp_path):
    first, second, read = _two_pages(ui_page, tmp_path,
                                     fixed_text=FixedText(temp_dirs=(str(tmp_path),)))

    assert first == second
    assert read == ["seen at 00:00 AM", "Rendered in 0000.0 ms", f"in {FIXED_TEMP}/a"]


def test_a_page_that_puts_its_own_text_back_is_shot_as_it_draws(ui_page, tmp_path):
    ui_page.set_viewport_size({"width": 390, "height": shot_height(390)})
    ui_page.evaluate(_DRAW, ["seen at 9:05 PM"])
    ui_page.evaluate("""() => {
      window.__putBack = 0;
      const lines = document.getElementById("fixed-lines");
      new MutationObserver(() => {
        for (const line of lines.querySelectorAll(":scope > p.line")) {
          if (line.textContent !== "seen at 9:05 PM") {
            window.__putBack += 1;
            line.textContent = "seen at 9:05 PM";
          }
        }
      }).observe(lines, { subtree: true, characterData: true, childList: true });
    }""")

    shots_dir = tmp_path / "shots"
    shots_dir.mkdir()
    shots, _ = shoot_page(ui_page, stem="back", theme="light", shots_dir=shots_dir, kept={},
                          again=False, require_stable=True, fixed_text=FixedText())

    # Each shot ends within its takes, with the page's own text put back after each write.
    assert [shot["band"] for shot in shots] == ["shown", "hidden"]
    assert ui_page.evaluate(_READ)["light"] == ["seen at 9:05 PM"]
    assert 2 <= ui_page.evaluate("() => window.__putBack") <= 4 * len(shots)
