// The addresses Home gives the launch log, worked out with no DOM so the Node tests can
// drive them. `#launch-<request id>` opens that launch's row of Home's Launches list and
// brings it into view; `#launches` brings the list itself into view. launches.ts follows
// both; a session's name in Home's tool boxes (and on the phone's Sessions row), the seat
// palette's `Open` and the lines under the box link to them.

/** The address of Home's Launches list. */
export const LIST_ADDRESS = "#launches";

/** The prefix of a launch's address on Home. */
const ADDRESS = "#launch-";

/** A launch's address on Home, `#launch-<request id>`. */
export function addressOf(request: string): string {
  return `${ADDRESS}${encodeURIComponent(request)}`;
}

/** The request id an address names; null for a hash that names no launch. */
export function requestOf(hash: string): string | null {
  if (!hash.startsWith(ADDRESS) || hash.length === ADDRESS.length) return null;
  try {
    return decodeURIComponent(hash.slice(ADDRESS.length));
  } catch {
    return null;
  }
}
