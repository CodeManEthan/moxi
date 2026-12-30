// What the gateway's pairing, sign-in and offline pages share: their look, their frame (the top
// line with `Moxi` as text and the page's plain name, then one column), a few DOM helpers,
// and the sign-in's last step. Those pages load before the phone holds a session, so they can
// read no asset that needs one, theme.css included, and the policy allows no inline style:
// each page adopts this stylesheet from its script. Its colours are read from tokens.json
// when the page is built: the default theme's, whatever theme the settings name, since
// these pages show before a session can read a setting. They follow the browser's scheme:
// the theme's light set on a light system, its dark set on a dark one.

import tokens from "../tokens.json" with { type: "json" };
import { type Line, PAIR_PLACE } from "./gate-model.ts";
import { HOME, KEY_STORAGE } from "./passkey.ts";

type Colour = "bg" | "bg-raised" | "border" | "border-strong" | "text" | "text-dim" | "accent" | "on-accent";

const THEMES: Record<string, { light: string; dark: string }> = tokens.$themes;

/** The default theme's sets: tokens.json's first theme. */
const { light: LIGHT, dark: DARK } = Object.values(THEMES)[0];

/** A theme colour as `light-dark()` of its light set's and dark set's values. */
function colour(name: Colour): string {
  const values: Record<string, string> = tokens[name].$extensions.moxi.sets;
  return `light-dark(${values[LIGHT]}, ${values[DARK]})`;
}

export const CSS = `
:root { color-scheme: light dark; }
*, *::before, *::after { box-sizing: border-box; }
body {
  margin: 0; background: ${colour("bg")}; color: ${colour("text")};
  font: 15px/1.5 ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
}
.top, main { width: min(400px, 100% - 32px); margin: 0 auto; }
.top { display: flex; align-items: baseline; gap: 20px; padding-top: 16px; }
.top .moxi { font-weight: 600; font-size: 16px; letter-spacing: .01em; }
.top .name { font-size: 14px; line-height: 20px; color: ${colour("text-dim")}; }
main { padding: 30px 0 16px; }
p { margin: 0; padding: 0 2px; overflow-wrap: anywhere; }
.say { font-size: 15px; line-height: 22px; }
.say + .say { margin-top: 8px; }
strong { font-weight: 600; }
.dim { font-size: 13px; line-height: 18px; color: ${colour("text-dim")}; }
.dim + .dim { margin-top: 8px; }
.say + .dim { margin-top: 22px; }
.place { white-space: nowrap; }
label { display: block; margin-top: 22px; }
label > span { display: block; font-size: 13px; line-height: 18px; color: ${colour("text-dim")}; padding: 0 2px 6px; }
input {
  font: inherit; font-size: 16px; width: 100%; height: 46px; padding: 0 12px;
  border: 1px solid ${colour("border-strong")}; border-radius: 7px; background: ${colour("bg-raised")}; color: inherit;
}
.lines:empty, .after:empty { display: none; }
button {
  display: block; width: 100%; height: 46px; margin-top: 22px; padding: 0 16px; border-radius: 7px;
  font: 600 15px/1 ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; cursor: pointer;
  border: 1px solid ${colour("border-strong")}; background: none; color: ${colour("text")};
}
button.go { border-color: ${colour("accent")}; background: ${colour("accent")}; color: ${colour("on-accent")}; }
button:disabled { opacity: 0.6; cursor: not-allowed; }
.lines { margin-top: 22px; }
.under { margin-top: 10px; }
.after { margin-top: 22px; }
.facts { margin-top: 22px; border-top: 1px solid ${colour("border")}; }
.facts > div {
  display: flex; justify-content: space-between; align-items: baseline; gap: 16px; padding: 12px 2px;
  border-bottom: 1px solid ${colour("border")}; font-size: 14px; line-height: 20px;
}
.facts .k { color: ${colour("text-dim")}; }
.facts .f { font-variant-numeric: tabular-nums; text-align: right; }
:focus-visible { outline: 2px solid ${colour("accent")}; outline-offset: 2px; }
[hidden] { display: none !important; }
`;

/** Adopts the pages' stylesheet. */
export function style(): void {
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(CSS);
  document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
}

/** A new element with `text` and `cls`. */
export function el<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string, cls?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls !== undefined) node.className = cls;
  return node;
}

/** A POST of `body` as JSON to an open route: `{status, data}`, status 0 when no answer
 * came. It never throws. */
export async function post(path: string, body: object): Promise<{ status: number; data: any }> {
  try {
    const answer = await fetch(path, {
      method: "POST", credentials: "same-origin", cache: "no-store",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(body),
    });
    const text = await answer.text();
    let data: any = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = null;
    }
    return { status: answer.status, data };
  } catch {
    return { status: 0, data: null };
  }
}

/** The last step of a sign-in: keep the key the answer gave, then open Moxi. False when
 * the answer holds no key or the browser keeps nothing. */
export function signedIn(data: any): boolean {
  if (typeof data?.key !== "string" || data.key === "") return false;
  try {
    localStorage.setItem(KEY_STORAGE, data.key);
  } catch {
    return false;
  }
  location.replace(HOME);
  return true;
}

/** A gate page's frame: the top line, `Moxi` as text and the page's plain `name`, the
 * title `<name> - Moxi`, and the page's one column, `main`, emptied. */
export function frame(main: HTMLElement, name: string): void {
  document.title = `${name} - Moxi`;
  const top = el("header", undefined, "top");
  top.append(el("span", "Moxi", "moxi"), el("span", name, "name"));
  main.before(top);
  main.replaceChildren();
}

/** A paragraph of `line`: heavy, plain or dim, the desk's place for pairing kept whole. */
export function paragraph(line: Line): HTMLParagraphElement {
  const node = el("p", undefined, line.weight === "dim" ? "dim" : "say");
  const holder = line.weight === "heavy" ? el("strong") : node;
  const [before, ...rest] = line.text.split(PAIR_PLACE);
  holder.append(before);
  for (const part of rest) holder.append(el("span", PAIR_PLACE, "place"), part);
  if (holder !== node) node.append(holder);
  return node;
}

/** `box` showing `lines`, one paragraph each. */
export function show(box: HTMLElement, lines: readonly Line[]): void {
  box.replaceChildren(...lines.map(paragraph));
}
