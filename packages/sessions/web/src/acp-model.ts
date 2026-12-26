import { uniqueLiveById } from "./live.ts";

export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
export type RecordLike = Record<string, unknown>;

/** `name` is the agent's own, null on the phone. */
export type InteractionOption = { option: string; name: string | null; kind: string };
export type Interaction = {
  interaction: string;
  session_id: string | null;
  session_key: string | null;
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
  /** The subagent the item came from; null for the main agent. */
  agent_id: string | null;
  turn_id: string | null;
  delivery: string | null;
  /** Which of Moxi's own lines a `moxi` item is; null on every other kind. */
  event: string | null;
  title: string | null;
  tool_kind: string | null;
  status: string | null;
  input: string | null;
  /** The call's output as JSON text; null on the phone, except from a turns that still sends it. */
  content: string | null;
  /** The call's content as the agent gave it, where `content` leaves some out; null where it
   * doesn't, on the phone, and from a turns that doesn't send it. */
  whole_content: string | null;
  locations: string[];
  plan: string | null;
  interaction: Interaction | null;
  collapsed: boolean | null;
};

export type Chat = {
  session: string | null; items: ChatItem[]; cursor: number; turn_self_started: boolean;
};
/** One entry of a session's list of agents: its id and its title, null when it has none. */
export type AgentTitle = { id: string; title: string | null };
export type LiveSession = {
  key: string | null;
  harness: string;
  session_id: string;
  asks: string[] | null;
  interactions: number | null;
  capabilities: string[];
  turn_open: boolean;
  /** The session's list of agents; empty when the list is null, absent or unreadable. */
  agents: AgentTitle[];
};

export type PickerOption = { value: Json; name: string };
export type Picker = {
  id: string;
  name: string;
  category: string;
  currentValue: Json;
  options: PickerOption[];
};

export type QuestionOption = { value: Json; label: string };
export type QuestionField = {
  name: string;
  label: string;
  kind: "string" | "number" | "boolean" | "enum" | "unsupported";
  required: boolean;
  options: QuestionOption[];
  description: string | null;
  defaultValue: Json;
  hasDefault: boolean;
  integer: boolean;
  minimum: number | null;
  maximum: number | null;
  minLength: number | null;
  maxLength: number | null;
  pattern: string | null;
};

export type PlanEntry = { content: string; status: string | null };
export type ToolBlock = {
  kind: "text" | "diff" | "other"; text: string; path: string | null;
  oldText: string | null; newText: string | null;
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

/** The paths of a `locations` list, null when it isn't one. A path the gateway took out is
 * null there, and is left out. */
function parseLocations(value: unknown): string[] | null {
  if (!Array.isArray(value)) return null;
  const paths: string[] = [];
  for (const one of value) {
    const path = object(one)?.path;
    if (path === null) continue;
    if (typeof path !== "string") return null;
    paths.push(path);
  }
  return paths;
}

/** What a tool call does in plain words, by its ACP kind, as turns' `CALL_WORDS` has them. */
const CALL_WORDS = new Map([
  ["read", "Read"], ["edit", "Edit"], ["delete", "Delete"], ["move", "Move"],
  ["search", "Search"], ["execute", "Run a command"], ["think", "Think"], ["fetch", "Fetch"],
  ["switch_mode", "Switch mode"],
]);
export const callWords = (kind: string | null): string => CALL_WORDS.get(kind ?? "") ?? "Use a tool";

/** Whether a tool call at `status` has output or may have: not one that is pending, or that
 * has no status yet. */
export const mayHaveOutput = (status: string | null): boolean =>
  status !== null && status !== "pending";

const ANSWER_WORDS = new Map([
  ["allow_once", "Allow once"], ["reject_once", "Reject once"], ["reject_always", "Reject always"],
]);
export type PhoneAnswer = { option: string; words: string };
/** A permission's answers as the phone offers them: each by its kind's words alone, since the
 * agent's name can hold the command. `left` is true when an option is not among them: one that
 * allows for good, since what it would allow is hidden there, one of an unknown kind, or two
 * or more that would read the same. */
export function phoneAnswers(options: readonly InteractionOption[]): { answers: PhoneAnswer[]; left: boolean } {
  const answers = options.flatMap(({ option, kind }) => {
    const words = ANSWER_WORDS.get(kind);
    const alone = options.filter((one) => one.kind === kind).length === 1;
    return words !== undefined && alone ? [{ option, words }] : [];
  });
  return { answers, left: answers.length < options.length };
}

export function parseInteraction(value: unknown): Interaction | null {
  const row = object(value);
  const detail = object(row?.detail);
  if (row === null || detail === null || typeof row.interaction !== "string"
      || typeof row.kind !== "string" || typeof row.title !== "string"
      || number(row.opened_at) === null || !Array.isArray(row.options)) return null;
  const options: InteractionOption[] = [];
  for (const value of row.options) {
    const option = object(value);
    if (option === null || typeof option.option !== "string"
        || (option.name !== null && typeof option.name !== "string") || typeof option.kind !== "string") return null;
    options.push({ option: option.option, name: option.name, kind: option.kind });
  }
  const locations = parseLocations(detail.locations);
  if (locations === null) return null;
  return {
    interaction: row.interaction,
    session_id: string(row.session_id),
    session_key: string(row.session_key),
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

export function parseInteractions(value: unknown, field: "interactions" | "asks" = "interactions"): Interaction[] | null {
  const source = Array.isArray(value) ? value : object(value)?.[field];
  if (!Array.isArray(source)) return null;
  const parsed = source.map(parseInteraction);
  return parsed.every((one) => one !== null) ? parsed as Interaction[] : null;
}

/** The entries of a session's `agents` that carry a text id. An entry's title is its
 * `description` when that is text; a list that isn't one gives no entry. */
function parseAgentTitles(value: unknown): AgentTitle[] {
  const entries = object(value)?.entries;
  if (!Array.isArray(entries)) return [];
  const out: AgentTitle[] = [];
  for (const entry of entries) {
    const row = object(entry);
    if (row === null || typeof row.id !== "string") continue;
    out.push({ id: row.id, title: string(row.description) });
  }
  return out;
}

/** The name a subagent shows by: its title in `agents`, or its id where the list has no
 * title for it (none, empty or only white space). Null for the main agent (`agentId`
 * null). */
export function agentName(agents: readonly AgentTitle[], agentId: string | null): string | null {
  if (agentId === null) return null;
  const title = agents.find((agent) => agent.id === agentId)?.title ?? null;
  return title !== null && title.trim() !== "" ? title : agentId;
}

/** A waiting request links to its sole live session and takes its agent title from that
 * row. Without any session match, a child can take its title from its sole roster holder. */
export function requestOrigin(sessions: readonly LiveSession[], one: Interaction): {
  session: LiveSession | null; agent: string | null;
} {
  const agentId = one.agent_id;
  const matches = sessions.filter((row) => row.session_id === one.session_id);
  const owner = uniqueLiveById(matches).get(one.session_id ?? "");
  if (matches.length > 0 || agentId === null) {
    const session = owner?.harness ? owner : null;
    return { session, agent: agentName(session?.agents ?? [], agentId) };
  }
  const holders = sessions.filter((row) => row.agents.some((agent) => agent.id === agentId));
  return { session: null, agent: agentName(holders.length === 1 ? holders[0].agents : [], agentId) };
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
    out.push({ key: string(row.key), harness: row.harness, session_id: row.session_id, capabilities,
               asks: strings(row.asks), interactions: number(facts?.interactions),
               turn_open: facts?.turn_open === true, agents: parseAgentTitles(row.agents) });
  }
  return out;
}

function parseChatItem(value: unknown): ChatItem | null {
  const row = object(value);
  if (row === null || typeof row.id !== "string" || number(row.cursor) === null
      || typeof row.kind !== "string" || number(row.at) === null) return null;
  const locations = parseLocations(row.locations);
  if (locations === null) return null;
  const interaction = row.interaction === null ? null : parseInteraction(row.interaction);
  if (row.interaction !== null && interaction === null) return null;
  return {
    id: row.id, cursor: row.cursor as number, kind: row.kind, at: row.at as number,
    role: string(row.role), text: string(row.text), state: string(row.state),
    reason: string(row.reason), by: string(row.by), agent_id: string(row.agent_id),
    turn_id: string(row.turn_id), delivery: string(row.delivery), event: string(row.event),
    title: string(row.title), tool_kind: string(row.tool_kind),
    status: string(row.status), input: string(row.input), content: string(row.content),
    whole_content: string(row.whole_content), locations, plan: string(row.plan), interaction, collapsed: typeof row.collapsed === "boolean" ? row.collapsed : null,
  };
}

export function parseChat(value: unknown): Chat | null {
  const row = object(value);
  if (row === null || !Array.isArray(row.items) || number(row.cursor) === null) return null;
  const items = row.items.map(parseChatItem);
  if (!items.every((one) => one !== null)) return null;
  return { session: string(row.session), items: items as ChatItem[], cursor: row.cursor as number,
           turn_self_started: row.turn_self_started === true };
}

/** What a chat section says after a read: that the chat can't be read when the read brought
 * no chat and none is held; a later read that brings one clears that, and leaves any other. */
export const CHAT_UNREADABLE = "Moxi can't read this chat right now.";
export function chatReadNote(read: Chat | null, held: Chat | null, message: string | null): string | null {
  if (read === null && held === null) return CHAT_UNREADABLE;
  return read !== null && message === CHAT_UNREADABLE ? null : message;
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
           cursor: Math.max(current?.cursor ?? 0, incoming.cursor),
           turn_self_started: incoming.turn_self_started };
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
    try { row = object(JSON.parse(text)); } catch { continue; }
    const id = string(row?.id);
    const name = string(row?.name);
    const category = string(row?.category);
    if (row === null || id === null || name === null || category === null) continue;
    if (!["mode", "model", "thought", "thought_level", "thought-level"].includes(category)) continue;
    if (row.type === "boolean" || !Array.isArray(row.options)) continue;
    if (!("currentValue" in row)) continue;
    const currentValue = pickerValue(row.currentValue);
    if (currentValue === null && row.currentValue !== null) continue;
    const options: PickerOption[] = [];
    const collect = (entries: unknown[]): void => {
      for (const value of entries) {
        const option = object(value);
        if (option === null) continue;
        if (Array.isArray(option.options)) { collect(option.options); continue; }
        const raw = "value" in option ? option.value : option.id;
        const optionName = string(option.name);
        if (raw === undefined || !jsonValue(raw) || optionName === null) continue;
        options.push({ value: raw as Json, name: optionName });
      }
    };
    collect(row.options);
    if (options.length === 0) continue;
    out.push({ id, name, category, currentValue: currentValue as Json, options });
  }
  return out;
}

function enumOptions(field: RecordLike): QuestionOption[] {
  if (Array.isArray(field.enum) && field.enum.every(jsonValue)) {
    return (field.enum as Json[]).map((value) => ({ value, label: String(value) }));
  }
  for (const key of ["oneOf", "anyOf"]) {
    const list = field[key];
    if (!Array.isArray(list) || list.length === 0) continue;
    const out: QuestionOption[] = [];
    let ok = true;
    for (const entry of list) {
      const row = object(entry);
      if (row === null || !("const" in row) || !jsonValue(row.const)) { ok = false; break; }
      out.push({ value: row.const as Json, label: string(row.title) ?? String(row.const) });
    }
    if (ok) return out;
  }
  return [];
}

const lengthLimit = (value: unknown): number | null =>
  typeof value === "number" && Number.isInteger(value) && value >= 0 ? value : null;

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
    const choices = enumOptions(field);
    const type = string(field.type);
    const kind = choices.length > 0 ? "enum"
      : type === "number" || type === "integer" ? "number"
      : type === "boolean" ? "boolean"
      : type === "string" ? "string" : "unsupported";
    out.push({
      name, label, kind, required: required.has(name), options: choices,
      description: string(field.description),
      defaultValue: "default" in field && jsonValue(field.default) ? field.default as Json : null,
      hasDefault: "default" in field && jsonValue(field.default),
      integer: type === "integer",
      minimum: number(field.minimum), maximum: number(field.maximum),
      minLength: lengthLimit(field.minLength), maxLength: lengthLimit(field.maxLength),
      pattern: string(field.pattern),
    });
  }
  return out;
}

/** Whether a required field can't be drawn, so Answer must not be offered. */
export function hasUndrawableRequired(fields: readonly QuestionField[]): boolean {
  return fields.some((field) => field.required && field.kind === "unsupported");
}

/** The errors in `content` against `fields`, by field label; empty when it fits. */
export function questionErrors(fields: readonly QuestionField[],
                               content: RecordLike): string[] {
  const errors: string[] = [];
  for (const field of fields) {
    const present = field.name in content && content[field.name] !== null
      && content[field.name] !== "";
    if (field.kind === "unsupported") {
      if (field.required) errors.push(`${field.label} can't be answered here.`);
      continue;
    }
    if (!present) {
      if (field.required) errors.push(`${field.label} is required.`);
      continue;
    }
    const value = content[field.name];
    if (field.kind === "enum") {
      if (!field.options.some((option) => JSON.stringify(option.value) === JSON.stringify(value))) {
        errors.push(`${field.label} must be one of the choices.`);
      }
    } else if (field.kind === "number") {
      if (typeof value !== "number" || !Number.isFinite(value)) {
        errors.push(`${field.label} must be a number.`);
      } else {
        if (field.integer && !Number.isInteger(value)) errors.push(`${field.label} must be a whole number.`);
        if (field.minimum !== null && value < field.minimum) errors.push(`${field.label} must be at least ${field.minimum}.`);
        if (field.maximum !== null && value > field.maximum) errors.push(`${field.label} must be at most ${field.maximum}.`);
      }
    } else if (field.kind === "string") {
      if (typeof value !== "string") errors.push(`${field.label} must be text.`);
      else {
        if (field.minLength !== null && value.length < field.minLength) {
          errors.push(`${field.label} must be at least ${field.minLength} characters.`);
        }
        if (field.maxLength !== null && value.length > field.maxLength) {
          errors.push(`${field.label} must be at most ${field.maxLength} characters.`);
        }
        if (field.pattern !== null) {
          try {
            if (!new RegExp(field.pattern).test(value)) errors.push(`${field.label} doesn't fit its pattern.`);
          } catch { /* an unreadable pattern is not enforced */ }
        }
      }
    } else if (field.kind === "boolean" && typeof value !== "boolean") {
      errors.push(`${field.label} must be yes or no.`);
    }
  }
  return errors;
}

/** How a closed interaction reads: a socket answer is through Moxi, never by you. */
export function closedWords(one: Interaction): string {
  if (one.by === "socket") return "answered through Moxi";
  return `${one.how ?? "closed"}${one.by ? ` by ${one.by}` : ""}`;
}

/** `text` parsed as JSON, or null when it isn't. */
export function parseJsonText(text: string | null): unknown {
  if (text === null) return null;
  try { return JSON.parse(text); } catch { return null; }
}

/** A plan sent as JSON text, as entries, or null when it isn't one. */
export function planEntries(plan: string | null): PlanEntry[] | null {
  const parsed = parseJsonText(plan);
  if (!Array.isArray(parsed)) return null;
  const out: PlanEntry[] = [];
  for (const entry of parsed) {
    const row = object(entry);
    if (row === null || typeof row.content !== "string") return null;
    out.push({ content: row.content, status: string(row.status) });
  }
  return out;
}

/** A tool call's content sent as JSON text, as blocks, or null when it isn't. */
export function toolBlocks(content: string | null): ToolBlock[] | null {
  const parsed = parseJsonText(content);
  if (!Array.isArray(parsed)) return null;
  const out: ToolBlock[] = [];
  for (const entry of parsed) {
    const row = object(entry);
    if (row === null) return null;
    if (row.type === "diff") {
      out.push({ kind: "diff", text: "", path: string(row.path),
                 oldText: string(row.oldText), newText: string(row.newText) });
    } else if (row.type === "content") {
      const inner = object(row.content);
      out.push({ kind: "text", text: string(inner?.text) ?? "", path: null,
                 oldText: null, newText: null });
    } else {
      out.push({ kind: "other", text: JSON.stringify(entry, null, 2), path: null,
                 oldText: null, newText: null });
    }
  }
  return out;
}

/** `text` as JSON pretty-printed when it parses, else as it stands. */
export function prettyJson(text: string | null): string {
  if (text === null) return "";
  const parsed = parseJsonText(text);
  return parsed === null ? text : JSON.stringify(parsed, null, 2);
}

export function actVisibility(live: LiveSession | null, items: readonly ChatItem[],
                              selfStarted = false) {
  const can = (name: string): boolean => live?.capabilities.includes(name) ?? false;
  const turnId = [...items].reverse().find((item) => item.turn_id !== null)?.turn_id ?? null;
  const open = live?.turn_open ?? false;
  return {
    send: can("chat"),
    next: can("chat") && open,
    interrupt: can("chat") && can("cancel") && open,
    cancel: can("cancel") && open,
    release: can("turn-end") && open && turnId !== null && selfStarted,
    turnId,
  };
}
