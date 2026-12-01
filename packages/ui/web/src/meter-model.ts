// The parts of `<moxi-ui-meter>` that need no document: the attributes it reads, the tones
// it takes, and how far along the bar its fill and its ticks reach.

/** The attributes of `<moxi-ui-meter>`. */
export const METER_ATTRIBUTES = ["value", "max", "tick", "label", "tone"] as const;

/** The tones a meter's fill can take; unset or any other word draws the plain fill. */
export const TONES = ["warn", "error", "faint"] as const;
export type Tone = (typeof TONES)[number];

/** The tone `value` names, or null for one that is unset or not one of the three. */
export function toneOf(value: string | null): Tone | null {
  return (TONES as readonly string[]).includes(value ?? "") ? (value as Tone) : null;
}

/** `text` as a finite number, or null for one that is unset, blank or not a number. */
export function numberOf(text: string | null): number | null {
  if (text === null || text.trim() === "") return null;
  const value = Number(text);
  return Number.isFinite(value) ? value : null;
}

/** How far along the bar the fill and the ticks reach, each from 0 to 1. */
export interface MeterReach {
  /** The fill: `value` over `max`, held to the bar; 0 with no value. */
  fill: number;
  /** The ticks: each number of `tick` over `max`, held to the bar, in the order given;
   * none with no tick. */
  ticks: number[];
  /** The value the meter reports, held to 0 and `max`; null with no value. */
  now: number | null;
  /** The bar's whole, `max`: 100 when it is unset, not a number, or not above 0. */
  max: number;
}

/** The numbers of a `tick` attribute: one or more, separated by commas or spaces; a part
 * that is not a number is left out. None for one that is unset or blank. */
export function ticksOf(text: string | null): number[] {
  if (text === null) return [];
  return text.split(/[\s,]+/).map((part) => numberOf(part)).filter((n): n is number => n !== null);
}

/** The meter's reach from its `value`, `max` and `tick` attributes as text. */
export function meterReach(value: string | null, max: string | null, tick: string | null): MeterReach {
  const whole = numberOf(max);
  const top = whole !== null && whole > 0 ? whole : 100;
  const held = (n: number): number => Math.min(top, Math.max(0, n));
  const used = numberOf(value);
  return {
    fill: used === null ? 0 : held(used) / top,
    ticks: ticksOf(tick).map((mark) => held(mark) / top),
    now: used === null ? null : held(used),
    max: top,
  };
}
