// The words of the gateway's pairing and sign-in pages, as lines that need no document:
// the computer's name, the lines for an answer a page's own table doesn't name, and each
// refusal. No text from an answer reaches a page: each answer has the page's own words.

/** How heavy a line of a gate page is: the reason in heavy words, what follows plain,
 * and the pointer dim. */
export type Weight = "heavy" | "plain" | "dim";
/** A line of a gate page. */
export type Line = { weight: Weight; text: string };

/** A line in heavy words. */
export const heavy = (text: string): Line => ({ weight: "heavy", text });
/** A plain line. */
export const plain = (text: string): Line => ({ weight: "plain", text });
/** A dim line. */
export const dim = (text: string): Line => ({ weight: "dim", text });

/** Where a phone is paired, at the desk. */
export const PAIR_PLACE = "Settings › ui › Pair a phone";

export const PAIR_AGAIN = `Pair again at the desk: ${PAIR_PLACE}.`;

/** The computer's name in a page's sentences: a tailnet name's first label, and any other
 * host whole. */
export function computer(host: string): string {
  const name = host.toLowerCase().replace(/\.$/, "");
  return name.endsWith(".ts.net") ? name.split(".")[0] : host;
}

/** What a page says for an answer that is no answer (status 0), a 503, or any status its
 * own table doesn't name. The page's button stays. */
export function statusLines(status: number, host: string): Line[] {
  if (status === 0) return [heavy("No answer from the computer."), plain("Check that it's awake, then try again.")];
  if (status === 503) {
    return [heavy(`Moxi on ${computer(host)} has no address for phones right now.`),
            plain("Settings › ui at the desk says why.")];
  }
  return [heavy(`The computer answered ${status}.`)];
}

/** What the pairing page says for an answer from begin or finish that isn't a 200. */
export function pairRefusal(step: "begin" | "finish", status: number, host: string): Line[] {
  if (status === 403) {
    return step === "begin"
      ? [heavy(`This pairing code was used or has expired; a code works once, for two minutes. ${PAIR_AGAIN}`)]
      : [heavy(`This pairing wasn't accepted: it expired, or the passkey didn't check out. ${PAIR_AGAIN}`)];
  }
  return statusLines(status, host);
}

/** What the sign-in page says for an answer from begin or finish that isn't a 200. */
export function signinRefusal(status: number, host: string): Line[] {
  if (status === 403) {
    return [heavy("Moxi didn't accept this passkey. The phone may have been removed, or the gateway's "
      + `address may have changed since it paired. ${PAIR_AGAIN}`)];
  }
  return statusLines(status, host);
}

/** A line of today's words: a passkey prompt that threw, or a browser that keeps nothing. */
export function said(text: string): Line[] {
  return [heavy(text)];
}
