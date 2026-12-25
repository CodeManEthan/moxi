/** The unresolved expiry obligations shared by `moxi comms notices` and the page. */

import type { Times } from "/m/ui/client.js";

export type NoticeState = "pending" | "queued" | "delivered" | "refused";

export interface ExpiryNotice {
  message_id: string;
  expired_recipient: string;
  source_author: string | null;
  source_sent_at: string | null;
  expired_at: string;
  state: NoticeState;
  owner: string | null;
  attempted_at: string | null;
  delivery: string | null;
  reason: string | null;
  resolved_at: string | null;
  resolved_by: string | null;
}

export interface Notices {
  state: "up" | "error";
  detail: string | null;
  notices: ExpiryNotice[];
}

const nullable = (value: unknown): string | null => typeof value === "string" ? value : null;
const noticeStates = new Set<NoticeState>(["pending", "queued", "delivered", "refused"]);

/** `/api/notices`, or null when the answer is not its declared shape. */
export function parseNotices(data: unknown): Notices | null {
  if (typeof data !== "object" || data === null) return null;
  const { state, detail, notices } = data as Record<string, unknown>;
  if (detail !== null && detail !== undefined && typeof detail !== "string") return null;
  if (state === "error") return { state, detail: detail ?? null, notices: [] };
  if (state !== "up" || !Array.isArray(notices)) return null;
  const kept = notices.flatMap((value): ExpiryNotice[] => {
    if (typeof value !== "object" || value === null) return [];
    const row = value as Record<string, unknown>;
    if (typeof row.message_id !== "string" || typeof row.expired_recipient !== "string"
        || typeof row.expired_at !== "string" || !noticeStates.has(row.state as NoticeState)) return [];
    return [{
      message_id: row.message_id,
      expired_recipient: row.expired_recipient,
      source_author: nullable(row.source_author),
      source_sent_at: nullable(row.source_sent_at),
      expired_at: row.expired_at,
      state: row.state as NoticeState,
      owner: nullable(row.owner),
      attempted_at: nullable(row.attempted_at),
      delivery: nullable(row.delivery),
      reason: nullable(row.reason),
      resolved_at: nullable(row.resolved_at),
      resolved_by: nullable(row.resolved_by),
    }];
  });
  return { state, detail: null, notices: kept };
}

export interface NoticeRow {
  key: string;
  name: string;
  where: string;
  fact: string;
  lead: string;
}

/** One page row, with the owner outcome stated rather than encoded by color. */
export function noticeRow(notice: ExpiryNotice, times: Times): NoticeRow {
  const source = notice.source_author === null ? "sender unknown" : `from ${notice.source_author}`;
  const owner = notice.owner === null ? "no queue owner" : notice.owner;
  const delivery = notice.delivery === null ? "" : ` · ${notice.delivery}`;
  const reason = notice.reason === null ? "" : ` · ${notice.reason}`;
  return {
    key: `${notice.message_id}:${notice.expired_recipient}`,
    name: notice.expired_recipient,
    where: `message ${notice.message_id} · ${source}`,
    fact: `${notice.state} · ${owner}${delivery}`,
    lead: `Expired ${times.moment(notice.expired_at)}${reason}`,
  };
}

/** The kinds of notice the page draws: a copy whose owner refused it fails; the rest wait on
 * their owner. */
export type NoticeKind = "failure" | "waiting";

/** One framed notice: the copies of one kind, each a line of its folded detail. */
export interface NoticeGroup {
  kind: NoticeKind;
  summary: string;
  cause: string;
  more: string;
  lines: { key: string; text: string }[];
}

const copies = (n: number): string => (n === 1 ? "1 message copy" : `${n} message copies`);

/** The notices as the page frames them: one failure notice for the copies whose owner
 * refused them, then one waiting notice for the rest, each newest first as listed; a kind
 * with no copy draws none. */
export function noticeGroups(notices: readonly ExpiryNotice[], times: Times): NoticeGroup[] {
  const line = (notice: ExpiryNotice): { key: string; text: string } => {
    const row = noticeRow(notice, times);
    return { key: row.key, text: [row.name, row.where, row.fact, row.lead].join(" · ") };
  };
  const refused = notices.filter((notice) => notice.state === "refused");
  const waiting = notices.filter((notice) => notice.state !== "refused");
  const groups: NoticeGroup[] = [];
  if (refused.length > 0) {
    groups.push({
      kind: "failure", summary: `${copies(refused.length)} expired and couldn't be handed to an owner`,
      cause: "Each still needs resolving: moxi comms notices --resolve marks one done.",
      more: `Show the ${refused.length === 1 ? "copy" : `${refused.length} copies`}`, lines: refused.map(line),
    });
  }
  if (waiting.length > 0) {
    groups.push({
      kind: "waiting", summary: `${copies(waiting.length)} expired undelivered`,
      cause: "Each waits on its owner: moxi comms notices --resolve marks one done.",
      more: `Show the ${waiting.length === 1 ? "copy" : `${waiting.length} copies`}`, lines: waiting.map(line),
    });
  }
  return groups;
}
