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
