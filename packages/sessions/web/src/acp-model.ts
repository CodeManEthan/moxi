export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
export type RecordLike = Record<string, unknown>;

export type InteractionOption = { option: string; name: string; kind: string };
export type Interaction = {
  interaction: string;
  session_id: string | null;
  agent_id: string | null;
  kind: string;
  title: string;
  detail: { title: string | null; kind: string | null; locations: string[]; rawInput: string | null };
  options: InteractionOption[];
  schema: string | null;
  turn_id: string | null;
  opened_at: number;
  closed_at: number | null;
  how: string | null;
  by: string | null;
};

export type ChatItem = {
  id: string;
  cursor: number;
  kind: string;
  at: number;
  role: string | null;
  text: string | null;
  state: string | null;
  reason: string | null;
  by: string | null;
  turn_id: string | null;
  delivery: string | null;
  title: string | null;
  tool_kind: string | null;
  status: string | null;
  input: string | null;
  content: string | null;
  locations: string[];
  plan: string | null;
  interaction: Interaction | null;
  collapsed: boolean | null;
};

export type Chat = { session: string | null; items: ChatItem[]; cursor: number };
export type LiveSession = {
  harness: string;
  session_id: string;
  capabilities: string[];
  turn_open: boolean;
};

export type PickerOption = { value: Json; name: string };
export type Picker = {
  id: string;
  name: string;
  category: string;
  currentValue: Json;
  options: PickerOption[];
};

export type QuestionField = {
  name: string;
  label: string;
  kind: "string" | "number" | "boolean" | "enum";
  required: boolean;
  options: Json[];
};

export const object = (value: unknown): RecordLike | null =>
  typeof value === "object" && value !== null && !Array.isArray(value) ? value as RecordLike : null;
const string = (value: unknown): string | null => typeof value === "string" ? value : null;
const number = (value: unknown): number | null =>
  typeof value === "number" && Number.isFinite(value) ? value : null;
const strings = (value: unknown): string[] | null =>
  Array.isArray(value) && value.every((one) => typeof one === "string") ? value : null;
const jsonValue = (value: unknown): value is Json => {
  if (value === null || ["boolean", "number", "string"].includes(typeof value)) return true;
  if (Array.isArray(value)) return value.every(jsonValue);
  const row = object(value);
  return row !== null && Object.values(row).every(jsonValue);
};

export function parseInteraction(value: unknown): Interaction | null {
  const row = object(value);
  const detail = object(row?.detail);
  if (row === null || detail === null || typeof row.interaction !== "string"
      || typeof row.kind !== "string" || typeof row.title !== "string"
      || number(row.opened_at) === null || !Array.isArray(row.options)) return null;
  const options: InteractionOption[] = [];
  for (const value of row.options) {
    const option = object(value);
    if (option === null || typeof option.option !== "string" || typeof option.name !== "string"
        || typeof option.kind !== "string") return null;
    options.push({ option: option.option, name: option.name, kind: option.kind });
  }
  const locations: string[] = [];
  if (!Array.isArray(detail.locations)) return null;
  for (const value of detail.locations) {
    const location = object(value);
    if (location === null || typeof location.path !== "string") return null;
    locations.push(location.path);
  }
  return {
    interaction: row.interaction,
    session_id: string(row.session_id),
    agent_id: string(row.agent_id),
    kind: row.kind,
    title: row.title,
    detail: {
      title: string(detail.title), kind: string(detail.kind), locations,
      rawInput: string(detail.rawInput),
    },
    options,
    schema: string(row.schema),
    turn_id: string(row.turn_id),
    opened_at: row.opened_at as number,
    closed_at: number(row.closed_at),
    how: string(row.how),
    by: string(row.by),
  };
}

export function parseInteractions(value: unknown): Interaction[] | null {
  const source = Array.isArray(value) ? value : object(value)?.interactions;
  if (!Array.isArray(source)) return null;
  const parsed = source.map(parseInteraction);
  return parsed.every((one) => one !== null) ? parsed as Interaction[] : null;
}

export function parseLiveSessions(value: unknown): LiveSession[] | null {
  const rows = object(value)?.sessions;
  if (!Array.isArray(rows)) return null;
  const out: LiveSession[] = [];
  for (const value of rows) {
    const row = object(value);
    const facts = object(row?.facts);
    const capabilities = strings(row?.capabilities);
    if (row === null || typeof row.harness !== "string" || typeof row.session_id !== "string"
        || capabilities === null) continue;
    out.push({ harness: row.harness, session_id: row.session_id, capabilities,
               turn_open: facts?.turn_open === true });
  }
  return out;
}

function parseChatItem(value: unknown): ChatItem | null {
  const row = object(value);
  if (row === null || typeof row.id !== "string" || number(row.cursor) === null
      || typeof row.kind !== "string" || number(row.at) === null) return null;
  const locations: string[] = [];
  if (!Array.isArray(row.locations)) return null;
  for (const value of row.locations) {
    const location = object(value);
    if (location === null || typeof location.path !== "string") return null;
    locations.push(location.path);
  }
  const interaction = row.interaction === null ? null : parseInteraction(row.interaction);
  if (row.interaction !== null && interaction === null) return null;
  return {
    id: row.id, cursor: row.cursor as number, kind: row.kind, at: row.at as number,
    role: string(row.role), text: string(row.text), state: string(row.state),
    reason: string(row.reason), by: string(row.by), turn_id: string(row.turn_id),
    delivery: string(row.delivery), title: string(row.title), tool_kind: string(row.tool_kind),
    status: string(row.status), input: string(row.input), content: string(row.content),
    locations, plan: string(row.plan), interaction, collapsed: typeof row.collapsed === "boolean" ? row.collapsed : null,
  };
}

export function parseChat(value: unknown): Chat | null {
  const row = object(value);
  if (row === null || !Array.isArray(row.items) || number(row.cursor) === null) return null;
  const items = row.items.map(parseChatItem);
  if (!items.every((one) => one !== null)) return null;
  return { session: string(row.session), items: items as ChatItem[], cursor: row.cursor as number };
}

/** Merge the latest state of each item without letting an update change its creation order. */
export function mergeChat(current: Chat | null, incoming: Chat): Chat {
  const latest = new Map<string, ChatItem>();
  for (const item of current?.items ?? []) latest.set(item.id, item);
  for (const item of incoming.items) {
    const held = latest.get(item.id);
    if (held === undefined || item.cursor >= held.cursor) latest.set(item.id, item);
  }
  const items = [...latest.values()].sort((left, right) =>
    left.at - right.at || left.id.localeCompare(right.id));
  return { session: incoming.session ?? current?.session ?? null, items,
           cursor: Math.max(current?.cursor ?? 0, incoming.cursor) };
}

function pickerValue(value: unknown): Json | null {
  return jsonValue(value) ? value : null;
}

export function parseOptions(value: unknown): Picker[] | null {
  const encoded = object(value)?.options;
  if (!Array.isArray(encoded) || !encoded.every((one) => typeof one === "string")) return null;
  const out: Picker[] = [];
  for (const text of encoded) {
    let row: RecordLike | null = null;
    try { row = object(JSON.parse(text)); } catch { return null; }
    const id = string(row?.id);
    const name = string(row?.name);
    const category = string(row?.category);
    const currentValue = pickerValue(row?.currentValue);
    if (row === null || id === null || name === null || category === null || currentValue === null
        || !Array.isArray(row.options)) return null;
    const options: PickerOption[] = [];
    for (const value of row.options) {
      const option = object(value);
      const picked = pickerValue(option?.value ?? option?.id);
      const optionName = string(option?.name);
      if (option === null || picked === null || optionName === null) return null;
      options.push({ value: picked, name: optionName });
    }
    if (["mode", "model", "thought", "thought_level", "thought-level"].includes(category)) {
      out.push({ id, name, category, currentValue, options });
    }
  }
  return out;
}

export function questionFields(schema: string | null): QuestionField[] {
  if (schema === null) return [];
  let root: RecordLike | null = null;
  try { root = object(JSON.parse(schema)); } catch { return []; }
  const properties = object(root?.properties);
  const required = new Set(strings(root?.required) ?? []);
  if (properties === null) return [];
  const out: QuestionField[] = [];
  for (const [name, raw] of Object.entries(properties)) {
    const field = object(raw);
    if (field === null) continue;
    const label = string(field.title) ?? name;
    const choices = Array.isArray(field.enum) && field.enum.every(jsonValue) ? field.enum as Json[] : [];
    const type = string(field.type);
    const kind = choices.length > 0 ? "enum"
      : type === "number" || type === "integer" ? "number"
      : type === "boolean" ? "boolean"
      : type === "string" ? "string" : null;
    if (kind !== null) out.push({ name, label, kind, required: required.has(name), options: choices });
  }
  return out;
}

export function actVisibility(live: LiveSession | null, items: readonly ChatItem[]) {
  const can = (name: string): boolean => live?.capabilities.includes(name) ?? false;
  const turnId = [...items].reverse().find((item) => item.turn_id !== null)?.turn_id ?? null;
  const open = live?.turn_open ?? false;
  return {
    send: can("chat"),
    next: can("chat") && open,
    interrupt: can("chat") && can("cancel") && open,
    cancel: can("cancel") && open,
    release: can("turn-end") && open && turnId !== null,
    turnId,
  };
}
