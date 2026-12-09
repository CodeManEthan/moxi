// The parts of `<moxi-ui-harness>` that need no document: the attributes it reads, the
// monogram a harness's name gives, the colour each mark takes, and its accessible name.
//
// The monogram depends on the name alone, so a harness shows the same letters on every
// page and every load, whatever else the page shows. ui holds no harness's display name:
// the page passes it in `label`.

/** The attributes of `<moxi-ui-harness>`. */
export const HARNESS_ATTRIBUTES = ["name", "label", "model", "size"] as const;

/** The sizes a mark takes besides the row's 20 px; unset or any other word is the row's. */
export const SIZES = { small: 16, large: 28, xlarge: 36 } as const;
export type Size = keyof typeof SIZES;

/** The five harnesses Moxi ships, each with its monogram and the kind colour it takes
 * (`--moxi-kind-<n>`). */
export const SHIPPED: Readonly<Record<string, { monogram: string; kind: number }>> = Object.freeze({
  claude: { monogram: "Cl", kind: 4 },
  codex: { monogram: "Cx", kind: 1 },
  grok: { monogram: "Gk", kind: 2 },
  muse: { monogram: "Mu", kind: 3 },
  antigravity: { monogram: "Ag", kind: 5 },
});

/** How much of its colour a mark's tint takes, over `--moxi-bg-raised`, in percent. */
export const TINT_PERCENT = 10;

/** What a mark is drawn as: a shipped harness in its kind colour, any other name in the
 * neutral dim colour, a queue job's command in the dim colour with `>_`, and `any` as an
 * outline only. */
export type Tone = "kind" | "neutral" | "command" | "any";

/** One drawn mark: its letters, its tone, and the CSS custom property its colour comes
 * from (null for `any`, which takes no colour). */
export interface Mark {
  name: string;
  monogram: string;
  tone: Tone;
  colour: string | null;
}

const SHIPPED_MONOGRAMS = new Set(Object.values(SHIPPED).map((row) => row.monogram));

function upper(letter: string): string {
  return letter.toLocaleUpperCase("en");
}

function lower(letter: string): string {
  return letter.toLocaleLowerCase("en");
}

/** The two letters a harness name not shipped gives: its first letter upper case and its
 * second lower case; if that is a shipped harness's, the first and the last; if that is one
 * too, the first and `x`. A one-letter name is that letter alone, and an empty one `?`. */
export function derivedMonogram(name: string): string {
  const letters = Array.from(name.trim());
  if (letters.length === 0) return "?";
  const first = upper(letters[0]);
  if (letters.length === 1) return first;
  const two = first + lower(letters[1]);
  if (!SHIPPED_MONOGRAMS.has(two)) return two;
  const ends = first + lower(letters[letters.length - 1]);
  if (!SHIPPED_MONOGRAMS.has(ends)) return ends;
  return `${first}x`;
}

/** The CSS custom property a harness's colour is read from: `--moxi-harness-<name>` for a
 * shipped one, which falls back to its kind colour. */
export function colourOf(name: string): string | null {
  const row = Object.hasOwn(SHIPPED, name) ? SHIPPED[name] : null;
  return row === null ? null : `var(--moxi-harness-${name}, var(--moxi-kind-${row.kind}))`;
}

/** The mark of one harness name. */
export function markOf(name: string): Mark {
  const key = name.trim();
  if (Object.hasOwn(SHIPPED, key)) {
    return { name: key, monogram: SHIPPED[key].monogram, tone: "kind", colour: colourOf(key) };
  }
  if (key === "command") return { name: key, monogram: ">_", tone: "command", colour: "var(--moxi-text-dim)" };
  if (key === "any") return { name: key, monogram: "*", tone: "any", colour: null };
  return { name: key, monogram: derivedMonogram(key), tone: "neutral", colour: "var(--moxi-text-dim)" };
}

/** The marks a `name` attribute draws: one per harness in a list separated by commas (a
 * queue job's `claude,codex`), each with its own mark; none for a name that is unset or
 * blank. */
export function marksOf(name: string | null): Mark[] {
  if (name === null) return [];
  return name.split(",").map((part) => part.trim()).filter((part) => part !== "").map(markOf);
}

/** The size `value` names, or null for the row's 20 px. */
export function sizeOf(value: string | null): Size | null {
  return value !== null && Object.hasOwn(SIZES, value) ? (value as Size) : null;
}

/** The mark's accessible name and tooltip: `<display name> · <model>`. The display name is
 * `label`, else `name` itself; without a model, the display name alone. Empty when neither
 * name nor label has words. */
export function titleOf(name: string | null, label: string | null, model: string | null): string {
  const shown = (label ?? "").trim() || (name ?? "").trim();
  if (shown === "") return "";
  const by = (model ?? "").trim();
  return by === "" ? shown : `${shown} · ${by}`;
}
