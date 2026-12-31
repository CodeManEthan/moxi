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

const PAIR_AGAIN = `Pair again at the desk: ${PAIR_PLACE}.`;

/** The computer's name in a page's sentences: a tailnet name's first label, and any other
 * host whole. */
export function computer(host: string): string {
  const name = host.toLowerCase().replace(/\.$/, "");
  return name.endsWith(".ts.net") ? name.split(".")[0] : host;
}

/** What a page says for an answer that is no answer (status 0), a 503, or any status its
 * own table doesn't name. A 503 whose `reason` is `"unread"` says the computer can't read
 * its list of phones for now. The page's button stays. */
export function statusLines(status: number, host: string, reason?: unknown): Line[] {
  if (status === 0) return [heavy("No answer from the computer."), plain("Check that it's awake, then try again.")];
  if (status === 503 && reason === "unread") {
    return [heavy(`Moxi on ${computer(host)} can't read its list of phones right now.`),
            plain("Try again in a moment.")];
  }
  if (status === 503) {
    return [heavy(`Moxi on ${computer(host)} has no address for phones right now.`),
            plain("Settings › ui at the desk says why.")];
  }
  return [heavy(`The computer answered ${status}.`)];
}

/** The pairing page's first screen: its sentence above the name, and the lines after
 * `Continue`. */
export function pairStart(host: string): { say: Line[]; after: Line[] } {
  return {
    say: [plain(`Pair this phone with Moxi on ${computer(host)}.`)],
    after: [dim("Next, this phone makes a passkey, so signing in later is one tap and an unlock."),
            dim("It will read Moxi's pages. It cannot launch, send or change a setting.")],
  };
}

/** A link that expired, was used, was reloaded or holds no code: said before a name is
 * typed, and when begin refuses the code. */
export const PAIR_EXPIRED: readonly Line[] = [
  heavy("This pairing link no longer works."),
  plain("A link works once, for two minutes, and not after the page is reloaded."),
  dim(`Make a new one at the desk: ${PAIR_PLACE}. Then scan it with this phone.`),
];

/** The second step, once the code is spent: with a platform passkey, or without one. */
export function pairSecond(name: string, passkey: boolean): { say: Line[]; button: string; after: Line[] } {
  const good = plain(`The link is good. Name: ${name}.`);
  return passkey
    ? { say: [good], button: "Create a passkey", after: [dim("Unlock the phone when it asks. Finish within two minutes.")] }
    : { say: [good, plain("This browser can't make a passkey on this phone.")], button: "Pair without a passkey",
        after: [dim("Without a passkey, this phone signs in again only by pairing again at the desk. "
                    + "Finish within two minutes.")] };
}

/** What the pairing page says for a name left empty. */
export const NAME_EMPTY: readonly Line[] = [heavy("Give the phone a name.")];

/** What the pairing page says for an answer from begin or finish that isn't a 200:
 * `ends` when the pairing can't go on, so the lines are the page's whole screen and no
 * button stays; else the lines go under the button, which stays. */
export function pairRefusal(step: "begin" | "finish", status: number, host: string,
                            reason?: unknown): { lines: readonly Line[]; ends: boolean } {
  if (step === "begin" && status === 403) return { lines: PAIR_EXPIRED, ends: true };
  if (step === "begin" && status === 400) return { lines: [heavy("A name is 1 to 64 characters on one line.")], ends: false };
  if (step === "finish" && status === 403) {
    return { lines: [heavy("This pairing wasn't accepted."),
                     plain("It took longer than two minutes, or the passkey didn't check out."),
                     dim(`Make a new link at the desk: ${PAIR_PLACE}.`)], ends: true };
  }
  if (step === "finish" && status === 409) {
    return { lines: [heavy("Moxi keeps at most 20 phones."),
                     plain("Remove one at the desk, in Settings › ui, then pair again.")], ends: true };
  }
  return { lines: statusLines(status, host, reason), ends: false };
}

/** The sign-in page's pointer for a phone paired without a passkey. */
const PAIRED_WITHOUT = dim(`Paired without a passkey? ${PAIR_AGAIN}`);

/** A signed-out phone's screen: its sentence, the button, and the lines after it. */
export function signedOut(host: string): { say: Line[]; button: string; after: Line[] } {
  return {
    say: [plain(`This phone is signed out of Moxi on ${computer(host)}.`)],
    button: "Sign in with a passkey",
    after: [dim("A sign-in lasts 7 days, or 12 hours without a visit."), PAIRED_WITHOUT],
  };
}

/** A phone removed at the desk, as begin's `ended` or finish's `reason` says: no button. */
export function removed(host: string): Line[] {
  return [heavy("This phone was removed at the desk."),
          plain(`Moxi on ${computer(host)} no longer takes its passkey. Nothing from Moxi is kept on this phone.`),
          dim(`To read Moxi here again, pair it again at the desk: ${PAIR_PLACE}.`)];
}

/** A passkey Moxi refused for no reason it says: `Try again` between the lines. */
export const SIGNIN_REFUSED: { say: readonly Line[]; button: string; after: readonly Line[] } = {
  say: [heavy("Moxi didn't take this phone's passkey."),
        plain("The phone may have been removed at the desk, or Moxi's address changed since it paired.")],
  button: "Try again",
  after: [dim(`If it still fails, pair again at the desk: ${PAIR_PLACE}.`)],
};

/** A browser with no passkeys: no button. */
export const NO_PASSKEYS: readonly Line[] = [heavy("This browser has no passkeys here."), PAIRED_WITHOUT];

/** A line of today's words: a passkey prompt that threw, or a browser that keeps nothing. */
export function said(text: string): Line[] {
  return [heavy(text)];
}
