import assert from "node:assert/strict";
import test from "node:test";

import { CONTENTS_DEPTH, parseInline, parseMarkdown, plainText, slug } from "../src/markdown-model.ts";

const text = (value) => ({ kind: "text", text: value });

test("front matter is left out and headings get unique ids and make the contents", () => {
  const { blocks, contents } = parseMarkdown([
    "---", "name: kestrel", "description: Reads the ledger.", "---", "# Kestrel", "", "## When to use", "",
    "### When to use", "#### Deep", "## Ünïcode & *marks* ##", "#", "Text.",
  ].join("\n"));
  assert.deepEqual(blocks.filter((block) => block.kind === "heading").map((block) => [block.level, block.id]),
                   [[1, "kestrel"], [2, "when-to-use"], [3, "when-to-use-2"], [4, "deep"], [2, "unicode-marks"],
                    [1, "section"]]);
  assert.equal(CONTENTS_DEPTH, 3);
  assert.deepEqual(contents, [
    { id: "kestrel", level: 1, text: "Kestrel" }, { id: "when-to-use", level: 2, text: "When to use" },
    { id: "when-to-use-2", level: 3, text: "When to use" }, { id: "unicode-marks", level: 2, text: "Ünïcode & marks" },
  ]);
  assert.equal(slug("  "), "section");
  // A text that only starts like front matter keeps its lines.
  assert.equal(parseMarkdown("---\nno end").blocks[0].kind, "rule");
});

test("raw HTML stays text, and only web and mail links keep their target", () => {
  const [para] = parseMarkdown('<script>alert(1)</script> and <img src=x onerror=alert(1)>').blocks;
  assert.deepEqual(para, { kind: "paragraph", children: [text("<script>alert(1)</script> and <img src=x onerror=alert(1)>")] });
  assert.deepEqual(parseInline("[a](javascript:void) [b](https://example.com/x \"t\") [c](references/x.md)"), [
    { kind: "link", href: null, children: [text("a")] }, text(" "),
    { kind: "link", href: "https://example.com/x", children: [text("b")] }, text(" "),
    { kind: "link", href: null, children: [text("c")] },
  ]);
  assert.deepEqual(parseInline("<https://example.com> ![a diagram](x.png)"), [
    { kind: "link", href: "https://example.com", children: [text("https://example.com")] }, text(" "), text("a diagram"),
  ]);
});

test("inline code, strong, emphasis and escapes", () => {
  assert.deepEqual(parseInline("run `moxi loadout install` **now**, *please*; snake_case_name \\*not\\*"), [
    text("run "), { kind: "code", text: "moxi loadout install" }, text(" "),
    { kind: "strong", children: [text("now")] }, text(", "), { kind: "em", children: [text("please")] },
    text("; snake_case_name *not*"),
  ]);
  assert.deepEqual(parseInline("``a ` b`` and `unclosed"), [{ kind: "code", text: "a ` b" }, text(" and `unclosed")]);
  assert.deepEqual(parseInline("2 * 3 * 4"), [text("2 * 3 * 4")]);
  assert.equal(plainText(parseInline("**a** `b` [c](https://x.y)")), "a b c");
});

test("fences, lists, quotes, tables and rules", () => {
  const { blocks } = parseMarkdown([
    "Intro line one", "line two.", "", "```toml", "name = \"x\"", "<b>raw</b>", "```", "",
    "- one", "  carried on", "- two", "  - nested", "", "1. first", "2. second", "",
    "> quoted", "> more", "", "| a | b |", "|:--|--:|", "| 1 | 2 \\| 3 |", "", "***",
    "~~~", "unclosed fence",
  ].join("\n"));
  assert.deepEqual(blocks.map((block) => block.kind),
                   ["paragraph", "code", "list", "list", "quote", "table", "rule", "code"]);
  assert.deepEqual(blocks[0].children, [text("Intro line one line two.")]);
  assert.deepEqual(blocks[1], { kind: "code", lang: "toml", text: "name = \"x\"\n<b>raw</b>" });
  const [one, two] = blocks[2].items;
  assert.deepEqual(one, [{ kind: "paragraph", children: [text("one carried on")] }]);
  assert.deepEqual(two.map((block) => block.kind), ["paragraph", "list"]);
  assert.deepEqual(two[1].items[0], [{ kind: "paragraph", children: [text("nested")] }]);
  assert.deepEqual([blocks[3].ordered, blocks[3].start, blocks[3].items.length], [true, 1, 2]);
  assert.deepEqual(blocks[4].children, [{ kind: "paragraph", children: [text("quoted more")] }]);
  assert.deepEqual(blocks[5].align, ["left", "right"]);
  assert.deepEqual(blocks[5].head, [[text("a")], [text("b")]]);
  assert.deepEqual(blocks[5].rows, [[[text("1")], [text("2 | 3")]]]);
  assert.deepEqual(blocks[7], { kind: "code", lang: "", text: "unclosed fence" });
});

test("a deep nest and a long text parse without running away", () => {
  const deep = parseMarkdown(">".repeat(40) + " deep");
  assert.equal(deep.blocks.length, 1);
  const long = parseMarkdown("*a ".repeat(5000));
  assert.equal(long.blocks.length, 1);
});

test("a 60 KB paragraph of marks that never close parses in time linear in its length", () => {
  // Each mark here opens and finds nothing to close it; a scan to the paragraph's end from
  // each one took seconds at this size.
  const size = 60_000;
  for (const unit of ["*x ", "_a ", "__a ", "[x", "![x", "*a _b [c d "]) {
    const source = unit.repeat(Math.ceil(size / unit.length));
    const started = performance.now();
    const { blocks } = parseMarkdown(source);
    const spent = performance.now() - started;
    assert.equal(blocks.length, 1);
    assert.equal(plainText(blocks[0].children), source.trimEnd(), unit);
    assert.ok(spent < 1000, `${JSON.stringify(unit)} took ${Math.round(spent)} ms`);
  }
});

test("emphasis and links pair as before around code spans and escapes", () => {
  assert.deepEqual(parseInline("*a `*` b*"), [{ kind: "em", children: [text("a "), { kind: "code", text: "*" }, text(" b")] }]);
  assert.deepEqual(parseInline("[a [b] c](https://x.test)"), [
    { kind: "link", href: "https://x.test", children: [text("a [b] c")] }]);
  assert.deepEqual(parseInline("[a \\] b](https://x.test)"), [
    { kind: "link", href: "https://x.test", children: [text("a ] b")] }]);
  assert.deepEqual(parseInline("[a [b](https://x.test)"), [text("[a "), { kind: "link", href: "https://x.test", children: [text("b")] }]);
});
