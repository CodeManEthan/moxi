// /pair.js: the pairing page's script. The page is opened from the QR code the computer
// shows, `/pair?n=...#c=<code>`. It takes the code from the fragment and drops it from the
// address, and checks it with `/api/pair/check`, which spends nothing: with no code, or a
// code the check says isn't live, it shows the expired screen before a name is typed. If
// the check gets no answer or another status, begin decides. Otherwise it asks for the
// phone's name and spends the code with `/api/pair/begin`. Then it makes a passkey and
// finishes with it, or, on a browser with no platform authenticator, offers to pair
// without one. Each step is a tap, so the passkey prompt runs in a gesture.

import { type Line, NAME_EMPTY, PAIR_EXPIRED, pairRefusal, pairSecond, pairStart, said } from "./gate-model.ts";
import { el, frame, post, show, signedIn, style } from "./gateway-page.ts";
import { creationOptions, credentialJson, defaultName, NAME_MAX, passkeyFailure } from "./passkey.ts";

async function model(): Promise<string | null> {
  const data = (navigator as Navigator & { userAgentData?: { getHighEntropyValues(hints: string[]): Promise<{ model?: string }> } }).userAgentData;
  if (data === undefined) return null;
  try {
    return (await data.getHighEntropyValues(["model"])).model ?? null;
  } catch {
    return null;
  }
}

async function platformPasskey(): Promise<boolean> {
  if (typeof PublicKeyCredential !== "function") return false;
  try {
    return await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable();
  } catch {
    return false;
  }
}

/** Whether `code` may still pair: false only when the check says it isn't live. */
async function live(code: string): Promise<boolean> {
  const answer = await post("/api/pair/check", { code });
  return !(answer.status === 200 && answer.data?.live === false);
}

/** `lines` in a new box of class `cls`. */
function box(lines: readonly Line[], cls: string): HTMLElement {
  const node = el("div", undefined, cls);
  show(node, lines);
  return node;
}

/** A button in the accent. */
function goButton(text: string): HTMLButtonElement {
  const button = el("button", text, "go");
  button.type = "button";
  return button;
}

async function start(): Promise<void> {
  style();
  const main = document.getElementById("moxi-pair") as HTMLElement;
  frame(main, "Pair this phone");
  const host = location.hostname;
  const code = new URLSearchParams(location.hash.slice(1)).get("c");
  // The code never stays in the address, the history or a bookmark.
  history.replaceState(null, "", location.pathname);
  /** The page's whole screen: `lines` alone, no button. */
  const ended = (lines: readonly Line[]): void => main.replaceChildren(box(lines, "say-box"));
  if (!code || !(await live(code))) {
    ended(PAIR_EXPIRED);
    return;
  }

  const first = pairStart(host);
  const label = el("label");
  const name = el("input");
  name.maxLength = NAME_MAX;
  name.required = true;
  name.autocomplete = "off";
  name.value = defaultName(navigator.userAgent, await model());
  label.append(el("span", "A name for this phone"), name);
  const next = goButton("Continue");
  const line = el("div", undefined, "lines");
  line.setAttribute("role", "status");
  main.append(box(first.say, "say-box"), label, next, line, box(first.after, "after"));

  let pairing: string | null = null;
  let options: PublicKeyCredentialCreationOptions | null = null;

  /** Finishes the pairing with `credential`; `again` is the step's button, which stays
   * for an answer that lets the pairing go on. */
  const finish = async (credential: object | null, again: HTMLButtonElement): Promise<void> => {
    const answer = await post("/api/pair/finish", { pairing, credential });
    if (answer.status === 200 && signedIn(answer.data)) return;
    if (answer.status === 200) {
      ended(said("This browser keeps no data for this page, so it can't stay signed in."));
      return;
    }
    const refused = pairRefusal("finish", answer.status, host, answer.data?.reason);
    if (refused.ends) {
      ended(refused.lines);
      return;
    }
    again.disabled = false;
    show(line, refused.lines);
  };

  next.addEventListener("click", async () => {
    const chosen = name.value.trim();
    if (!chosen) {
      show(line, NAME_EMPTY);
      return;
    }
    next.disabled = name.disabled = true;
    show(line, []);
    const answer = await post("/api/pair/begin", { code, name: chosen });
    if (answer.status !== 200 || typeof answer.data?.pairing !== "string") {
      const refused = pairRefusal("begin", answer.status, host, answer.data?.reason);
      if (refused.ends) {
        ended(refused.lines);
        return;
      }
      next.disabled = name.disabled = false;
      show(line, refused.lines);
      return;
    }
    pairing = answer.data.pairing;
    try {
      options = creationOptions(answer.data.options);
    } catch {
      options = null;
    }
    const passkey = options !== null && await platformPasskey();
    const second = pairSecond(chosen, passkey);
    const button = goButton(second.button);
    main.replaceChildren(box(second.say, "say-box"), button, line, box(second.after, "after"));
    show(line, []);
    button.addEventListener("click", async () => {
      button.disabled = true;
      show(line, []);
      if (!passkey) {
        await finish(null, button);
        return;
      }
      let made: Credential | null;
      try {
        made = await navigator.credentials.create({ publicKey: options as PublicKeyCredentialCreationOptions });
      } catch (error) {
        button.disabled = false;
        show(line, said(passkeyFailure(error)));
        return;
      }
      if (made === null) {
        button.disabled = false;
        show(line, said(passkeyFailure(null)));
        return;
      }
      await finish(credentialJson(made as PublicKeyCredential), button);
    });
  });
}

void start();
