// <moxi-comms-mail>: comms' row on Home. It reports to Home, with a `moxi-home-row` event,
// how much mail waits for names no live session holds, and whose it is, from `/api/mail`,
// with the count as its `waiting` figure. It draws nothing itself: Home draws the row, as a
// link to the comms page.
//
// Which layout Home is in comes from ui's topic `modules`: the desk layout while a present
// module declares a `tools` component, the rows until the first value says so. On the rows
// (the phone's Home always) it reports the one line it always did, and reports no row
// while the daemon is offline or erroring, which Health reports; a read that fails keeps
// the last line. On the desk it also reads `/api/mail-state` and reports an item per name
// and per ask comms counts (`deskLine`, `mail-model.ts`); a read that fails, or a daemon
// offline or erroring, keeps the last good report with `unread`, until the next good
// read. A change of layout reports again. A route that answers 404 reports null.
//
// It reads when it is connected, when the document is shown again, and every 30 s while
// the document is visible. On the phone it reads only `/api/mail`, the one route the
// gateway serves.

import { api, gateway, subscribe, times } from "/m/ui/client.js";

import type { Mail, MailLine, Owed } from "./mail-model.ts";
import { deskLine, isDesk, mailLine, parseMail, parseOwed } from "./mail-model.ts";

const TAG = "moxi-comms-mail";
/** How often the mail is read while the document is visible. */
const READ_MS = 30_000;

/** What one read came to: a good value, a failure, or a route that is gone. */
type Read<T> = { value: T } | { failed: true } | { gone: true };

async function read<T>(path: string, parse: (data: unknown) => T | null): Promise<Read<T>> {
  try {
    const answer = await api("comms", path);
    if (answer.status === 404) return { gone: true };
    if (answer.status !== 200) return { failed: true };
    const value = parse(answer.data);
    return value === null ? { failed: true } : { value };
  } catch {
    return { failed: true };
  }
}

export class CommsMail extends HTMLElement {
  #timer: ReturnType<typeof setInterval> | undefined;
  #stopModules: (() => void) | null = null;
  #reading = false;
  /** Whether Home is the desk layout, as ui's topic `modules` last said. */
  #desk = false;
  /** The last mail read in `state` `up`, and the last asks read. */
  #mail: Mail | null = null;
  #owed: Owed[] | null = null;
  /** The last report, as JSON; null before the first. */
  #said: string | null = null;
  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#read();
  };

  connectedCallback(): void {
    document.addEventListener("visibilitychange", this.#shown);
    this.#timer = setInterval(this.#shown, READ_MS);
    if (!gateway()) {
      this.#stopModules = subscribe("ui", "modules", (data) => {
        const desk = isDesk(data);
        if (desk === this.#desk) return;
        this.#desk = desk;
        void this.#read();
      });
    }
    void this.#read();
  }

  disconnectedCallback(): void {
    document.removeEventListener("visibilitychange", this.#shown);
    clearInterval(this.#timer);
    this.#stopModules?.();
    this.#stopModules = null;
    this.#said = null;
  }

  async #read(): Promise<void> {
    if (this.#reading) return;
    this.#reading = true;
    const desk = this.#desk;
    try {
      const mail = await read("api/mail", parseMail);
      const owed = desk ? await read("api/mail-state", parseOwed) : null;
      if (!this.isConnected) return;
      if ("gone" in mail || (owed !== null && "gone" in owed)) {
        this.#report(null);
        return;
      }
      if (!desk) {
        if ("value" in mail) this.#report(mailLine(mail.value, Date.now() / 1000, times));
        return;
      }
      let unread = !("value" in mail) || mail.value.state !== "up";
      if ("value" in mail && mail.value.state === "up") this.#mail = mail.value;
      if (owed !== null && "value" in owed) this.#owed = owed.value;
      else unread = true;
      if (desk === this.#desk) {
        this.#report(deskLine({ mail: this.#mail, owed: this.#owed, unread }, Date.now() / 1000, times));
      }
    } finally {
      this.#reading = false;
      // The layout changed while this read ran: read for the layout it is now.
      if (desk !== this.#desk && this.isConnected) void this.#read();
    }
  }

  /** Tells Home the row's report when it changed. */
  #report(line: MailLine | null): void {
    const said = JSON.stringify(line);
    if (said === this.#said) return;
    this.#said = said;
    this.dispatchEvent(new CustomEvent("moxi-home-row", { detail: line, bubbles: true, composed: true }));
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, CommsMail);
