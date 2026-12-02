// The parts of `<moxi-ui-spark>` that need no document: the attributes it reads, the values
// it draws, and where each point of its line falls.

import { numberOf } from "./meter-model.ts";

/** The attributes of `<moxi-ui-spark>`. */
export const SPARK_ATTRIBUTES = ["values", "min", "max", "label"] as const;

/** The values a `values` attribute lists, separated by commas or spaces, in order. An entry
 * that is not a number (`-`, `none`) is a gap: null. */
export function sparkValues(text: string | null): (number | null)[] {
  if (text === null) return [];
  return text.split(/[\s,]+/).filter((part) => part !== "").map((part) => {
    const value = Number(part);
    return Number.isFinite(value) ? value : null;
  });
}

/** A point of the line, each coordinate from 0 to 1: `x` from the left, `y` from the top. */
export interface SparkPoint {
  x: number;
  y: number;
}

/** The line as it is drawn: its runs, each a run of points with no gap in it, and its last point. */
export interface SparkLine {
  runs: SparkPoint[][];
  last: SparkPoint | null;
}

/**
 * Where each value falls. The values are spread evenly from the left edge to the right,
 * one value alone at the right. The bottom is `min` and the top `max`, each the values'
 * own when unset, and a value past either is held to it. With the bottom and the top the
 * same, every point sits halfway up. A gap breaks the line into runs; a run of one point
 * draws as a dot, and the last value that is a number is the last point.
 */
export function sparkLine(values: readonly (number | null)[], min: string | null = null,
                          max: string | null = null): SparkLine {
  const numbers = values.filter((value): value is number => value !== null);
  if (numbers.length === 0) return { runs: [], last: null };
  const low = numberOf(min) ?? Math.min(...numbers);
  const high = numberOf(max) ?? Math.max(...numbers);
  const span = high - low;
  const x = (i: number): number => (values.length === 1 ? 1 : i / (values.length - 1));
  const y = (value: number): number => {
    if (span <= 0) return 0.5;
    const held = Math.min(high, Math.max(low, value));
    return 1 - (held - low) / span;
  };
  const runs: SparkPoint[][] = [];
  let run: SparkPoint[] = [];
  let last: SparkPoint | null = null;
  values.forEach((value, i) => {
    if (value === null) {
      if (run.length > 0) runs.push(run);
      run = [];
      return;
    }
    last = { x: x(i), y: y(value) };
    run.push(last);
  });
  if (run.length > 0) runs.push(run);
  return { runs, last };
}
