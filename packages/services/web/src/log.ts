import { css, html, nothing } from "lit";

import { api, times } from "/m/ui/client.js";

export interface LogLine {
  at: string | null;
  text: string;
}

export interface LogValue {
  lines: LogLine[];
  problem: string | null;
}

const POLL_MS = 5000;
const FAILED = { lines: [], problem: "The log could not be read." };

export const logStyles = css`
  .log-line { display: block; min-height: 1.5em; font: 12px/1.5 var(--moxi-font-mono, monospace); white-space: pre; }
  .log-line time { color: var(--moxi-text-dim); margin-inline-end: 1em; }
  .log-preview { margin: 0 0 6px; }
  .log-preview .log-line { overflow: hidden; text-overflow: ellipsis; }
  .log-view { min-width: 0; }
  .log-view .log-back { color: var(--moxi-accent); }
  .log-view h1 { overflow-wrap: anywhere; }
  .log-scroll { min-width: 0; max-height: 60vh; overflow: auto; overflow-anchor: none;
                margin: 12px 0; padding: 8px; border: 1px solid var(--moxi-border);
                border-radius: var(--moxi-radius); background: var(--moxi-bg-raised); }
  .log-scroll .log-line { white-space: pre-wrap; overflow-wrap: anywhere; }
  .log-view .det { border-top: 0; }
`;

function isLine(value: unknown): value is LogLine {
  if (typeof value !== "object" || value === null) return false;
  const line = value as Partial<LogLine>;
  return typeof line.text === "string" && (line.at === null || typeof line.at === "string");
}

export function parseLog(value: unknown): LogValue | null {
  if (typeof value !== "object" || value === null) return null;
  const log = value as Partial<LogValue>;
  if (!Array.isArray(log.lines) || !log.lines.every(isLine)) return null;
  if (log.problem !== null && typeof log.problem !== "string") return null;
  return { lines: log.lines, problem: log.problem };
}

export function logPath(id: string, count: 5 | 200): string {
  return `api/log?id=${encodeURIComponent(id)}&lines=${count}`;
}

export function logLines(lines: readonly LogLine[], { preview = false } = {}) {
  return lines.map((line) => {
    const at = line.at;
    const words = at === null ? "" : preview ? times.clock(at, { showSeconds: true })
      : times.moment(at, { showSeconds: true });
    const time = at === null ? nothing : html`<time datetime=${at}>${words}</time>`; // noqa: MX7 -- HTML datetime takes a machine stamp
    return html`<code class="log-line">${time}${line.text}</code>`;
  });
}

/** The full log's read, followed by another after five seconds if still visible. */
export function followLog(id: string, changed: (value: LogValue) => void): () => void {
  let stopped = false;
  let reading = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const visible = () => document.visibilityState === "visible";
  const read = async () => {
    if (stopped || reading || !visible()) return;
    reading = true;
    try {
      const answer = await api("services", logPath(id, 200));
      if (!stopped) changed((answer.status === 200 ? parseLog(answer.data) : null) ?? FAILED);
    } finally {
      reading = false;
      if (!stopped && visible()) timer = setTimeout(read, POLL_MS);
    }
  };
  const visibility = () => {
    clearTimeout(timer);
    void read();
  };
  document.addEventListener("visibilitychange", visibility);
  void read();
  return () => {
    stopped = true;
    clearTimeout(timer);
    document.removeEventListener("visibilitychange", visibility);
  };
}

/** How many lines scrolled off the front of the tail, where the two reads overlap. */
export function droppedLines(before: readonly LogLine[], after: readonly LogLine[]): number {
  for (let dropped = Math.max(0, before.length - after.length); dropped < before.length; dropped += 1) {
    if (before.slice(dropped).every((line, i) => line.at === after[i].at && line.text === after[i].text)) {
      return dropped;
    }
  }
  return 0;
}
