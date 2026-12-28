// What Comms sends to Home's right panel from the open asks in its mail-state read.

import { addressPath, threadAddress } from "./address-model.ts";
import { operatorAddresses, parseMailState } from "./agents-model.ts";

export interface PanelFeed {
  tiles: [];
  items: Array<{ key: string; at: string; kind: "ask"; title: string; words: string; href: string }>;
}

/** The open asks to the operator, or null if mail state could not be read. */
export function panelFeed(data: unknown): PanelFeed | null {
  const mail = parseMailState(data);
  if (mail?.state !== "up" || !Array.isArray((data as { asks?: unknown }).asks)) return null;
  const operators = operatorAddresses(mail);
  operators.add("operator");
  const items = new Map<string, PanelFeed["items"][number]>();
  for (const ask of mail.asks) {
    if (!operators.has(ask.awaited) || operators.has(ask.asker) || ask.asker === "") continue;
    const at = new Date(ask.at * 1_000);
    if (!Number.isFinite(at.getTime())) continue;
    const key = `ask/${ask.message_id}`;
    items.set(key, {
      key,
      at: at.toISOString(), // noqa: MX7 -- feed protocol carries an ISO record stamp
      kind: "ask",
      title: ask.asker,
      words: "asks you",
      href: addressPath(threadAddress(ask.asker, ask.awaited)),
    });
  }
  return { tiles: [], items: [...items.values()] };
}
