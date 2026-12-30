// Signed in's model, with no DOM so the Node tests can drive it: `/api/signins`' answer.

/** One sign-in or key, as `/api/signins` gives it. `id` is a key the page keeps and never
 * draws. */
export interface Signin {
  id: string;
  label: string | null;
  app: string | null;
  client_name: string | null;
  kind: "sign-in" | "key";
  identity: string | null;
  made: number | null;
  used: number | null;
  stale: boolean | null;
  facilitate: boolean;
  state: string;
  revoked: number | null;
  revoked_by: string | null;
}

/** `/api/signins`' answer. */
export interface Signins {
  state: "up" | "error";
  detail: string | null;
  today: string | null;
  live: Signin[];
  ended: Signin[];
}

function text(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

function number(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function signin(value: unknown): Signin | null {
  if (typeof value !== "object" || value === null) return null;
  const row = value as Record<string, unknown>;
  const id = text(row.id);
  if (id === null) return null;
  return {
    id,
    label: text(row.label),
    app: text(row.app),
    client_name: text(row.client_name),
    kind: row.kind === "key" ? "key" : "sign-in",
    identity: text(row.identity),
    made: number(row.made),
    used: number(row.used),
    stale: typeof row.stale === "boolean" ? row.stale : null,
    facilitate: row.facilitate === true,
    state: text(row.state) ?? "live",
    revoked: number(row.revoked),
    revoked_by: text(row.revoked_by),
  };
}

function rows(value: unknown): Signin[] {
  return Array.isArray(value) ? value.map(signin).filter((one): one is Signin => one !== null) : [];
}

/** The answer from `/api/signins`' data; null when the data is no answer at all. */
export function parseSignins(data: unknown): Signins | null {
  if (typeof data !== "object" || data === null || Array.isArray(data)) return null;
  const d = data as Record<string, unknown>;
  if (d.state !== "up" && d.state !== "error") return null;
  return { state: d.state, detail: text(d.detail), today: text(d.today), live: rows(d.live), ended: rows(d.ended) };
}
