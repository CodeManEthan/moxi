// /signin.js: the sign-in page's script. It fetches a challenge as the page loads (a begin
// stores nothing on the computer, and its challenge lives a minute), so the button's tap
// goes straight to the passkey prompt, then sends the assertion to `/api/signin/finish`.
//
// Begin's `ended` and finish's `reason` say "removed" for a phone removed at the desk: the
// page then shows that with no button, before any tap when begin says it. A reload offers
// the sign-in again, for a phone paired anew that offered its old passkey: the page marks
// its history entry when it shows the removed screen, and a load of a marked entry signs
// in. Any other refused finish shows the refused screen, whose `Try again` runs the prompt
// with a new challenge.

import {
  type Line, NO_PASSKEYS, removed, said, SIGNIN_REFUSED, signedOut, statusLines,
} from "./gate-model.ts";
import { el, frame, post, show, signedIn, style } from "./gateway-page.ts";
import { credentialJson, passkeyFailure, requestOptions } from "./passkey.ts";

/** A challenge older than this is fetched again before the prompt. */
const FRESH_MS = 45_000;
/** The mark of a history entry that showed the removed screen. */
const SHOWN_REMOVED = "moxi-removed";

/** `lines` in a new box of class `cls`. */
function box(lines: readonly Line[], cls: string): HTMLElement {
  const node = el("div", undefined, cls);
  show(node, lines);
  return node;
}

async function start(): Promise<void> {
  style();
  const main = document.getElementById("moxi-signin") as HTMLElement;
  frame(main, "Sign in");
  const host = location.hostname;
  const reloaded = (history.state as Record<string, unknown> | null)?.[SHOWN_REMOVED] === true;
  // The address drops `n`, which only kept a cached answer from matching.
  history.replaceState(null, "", location.pathname);

  const line = el("div", undefined, "lines");
  line.setAttribute("role", "status");
  /** The page's whole screen: `lines` alone, no button. */
  const ended = (lines: readonly Line[]): void => {
    line.replaceChildren();
    main.replaceChildren(box(lines, "say-box"));
  };
  let gone = false;
  const showRemoved = (): void => {
    gone = true;
    history.replaceState({ [SHOWN_REMOVED]: true }, "", location.pathname);
    ended(removed(host));
  };

  let options: PublicKeyCredentialRequestOptions | null = null;
  let fetchedAt = 0;
  /** A new challenge: true when it came; false when the page now says why not. */
  const fetchOptions = async (): Promise<boolean> => {
    const answer = await post("/api/signin/begin", {});
    if (answer.status !== 200) {
      show(line, statusLines(answer.status, host));
      return false;
    }
    if (answer.data?.ended === "removed" && !reloaded) {
      showRemoved();
      return false;
    }
    try {
      options = requestOptions(answer.data.options);
    } catch {
      show(line, said("The computer's answer couldn't be read. Reload the page."));
      return false;
    }
    fetchedAt = Date.now();
    return true;
  };

  const ready = await fetchOptions();
  if (gone) return;
  if (typeof PublicKeyCredential !== "function" || navigator.credentials === undefined) {
    ended(NO_PASSKEYS);
    return;
  }

  const first = signedOut(host);
  const go = el("button", first.button, "go");
  go.type = "button";
  main.append(box(first.say, "say-box"), go, line, box(first.after, "after"));

  /** The refused screen: its lines and `Try again`, which signs in again from a new challenge. */
  const refused = (): void => {
    const again = el("button", SIGNIN_REFUSED.button);
    again.type = "button";
    again.addEventListener("click", () => void signIn(again, true));
    line.replaceChildren();
    main.replaceChildren(box(SIGNIN_REFUSED.say, "say-box"), again, line, box(SIGNIN_REFUSED.after, "after"));
  };

  /** Runs the prompt and finishes with its assertion; `button` is the screen's button. */
  const signIn = async (button: HTMLButtonElement, fresh: boolean): Promise<void> => {
    button.disabled = true;
    show(line, []);
    if (fresh || options === null || Date.now() - fetchedAt > FRESH_MS) {
      if (!(await fetchOptions())) {
        button.disabled = false;
        return;
      }
    }
    let asserted: Credential | null;
    try {
      asserted = await navigator.credentials.get({ publicKey: options as PublicKeyCredentialRequestOptions });
    } catch (error) {
      button.disabled = false;
      show(line, said(passkeyFailure(error)));
      return;
    }
    // Each challenge is spent by one sign-in; the next try fetches another.
    fetchedAt = 0;
    if (asserted === null) {
      button.disabled = false;
      show(line, said(passkeyFailure(null)));
      return;
    }
    const answer = await post("/api/signin/finish", { credential: credentialJson(asserted as PublicKeyCredential) });
    if (answer.status === 200 && signedIn(answer.data)) return;
    if (answer.status === 200) {
      button.disabled = false;
      show(line, said("This browser keeps no data for this page, so it can't stay signed in."));
    } else if (answer.status === 403 && answer.data?.reason === "removed") {
      showRemoved();
    } else if (answer.status === 403) {
      refused();
    } else {
      button.disabled = false;
      show(line, statusLines(answer.status, host, answer.data?.reason));
    }
  };

  go.addEventListener("click", () => void signIn(go, !ready));
}

void start();
