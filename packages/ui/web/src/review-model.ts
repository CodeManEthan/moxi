// The shell's line about install choices with no DOM: what `GET /m/ui/api/settings/review`
// answered, the line's words and where it links. The Settings page sends `REVIEW_EVENT` on
// the window after it answers a choice or saves, and the shell reads the review again.

/** The event the Settings page sends once an answer or a save may have changed the count. */
export const REVIEW_EVENT = "moxi-install-choices";

/** The route counts choices that are neither answered nor settled and names the first
 * module holding one in the Settings list's order. */
export interface Review {
  count: number;
  module: string | null;
}

/** The review from the route's answer, or null when it gave none the shell can read. */
export function reviewOf(status: number, data: unknown): Review | null {
  if (status !== 200 || data === null || typeof data !== "object") return null;
  const said = data as Record<string, unknown>;
  if (typeof said.count !== "number" || !Number.isInteger(said.count) || said.count < 0) return null;
  return { count: said.count, module: typeof said.module === "string" && said.module !== "" ? said.module : null };
}

/** The line and its link while choices wait: `N install choices to review`, linking to
 * the Settings page's first module holding one; null when the line doesn't show. */
export function reviewLine(review: Review | null): { text: string; route: string } | null {
  if (review === null || review.count === 0) return null;
  const route = review.module === null ? "settings" : `settings/${review.module}`;
  return { text: `${review.count} install ${review.count === 1 ? "choice" : "choices"} to review`, route };
}
