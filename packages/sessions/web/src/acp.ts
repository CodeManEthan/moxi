import { css, html, LitElement, nothing } from "lit";
import { repeat } from "lit/directives/repeat.js";
import {
  api, confirm, gateway, gatewayActs, installed, navigate, subscribe,
} from "/m/ui/client.js";
import {
  actVisibility, agentName, callWords, chatReadNote, closedWords, hasUndrawableRequired, mayHaveOutput, mergeChat, object,
  parseChat, parseInteractions, parseLiveSessions, parseOptions, phoneAnswers, planEntries, prettyJson,
  questionErrors, questionFields, requestAgentName, toolBlocks,
} from "./acp-model.ts";
import type {
  AgentTitle, Chat, ChatItem, Interaction, Json, LiveSession, Picker, QuestionField, RecordLike,
} from "./acp-model.ts";

const BASE = css`
  :host { display: block; color: var(--moxi-text); }
  button, input, select, textarea { font: inherit; }
  button { color: var(--moxi-text); }
  button, select { min-height: 30px; }
  button { border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius); background: var(--moxi-bg); padding: 4px 9px; cursor: pointer; }
  button.primary { background: var(--moxi-accent); color: var(--moxi-on-accent); border-color: transparent; }
  button.danger { color: var(--moxi-danger); }
  .dim { color: var(--moxi-text-dim); }
  .status { margin: 6px 0 0; color: var(--moxi-text-dim); }
  pre { white-space: pre-wrap; overflow-wrap: anywhere; font: inherit; }
`;

/** Whether the phone shows `one` with its command hidden: every permission there. */
const hidden = (one: Interaction): boolean => gateway() && one.kind === "permission";
const interactionTitle = (one: Interaction): string => hidden(one) ? callWords(one.detail.kind)
  : one.detail.title || one.title || (one.kind === "permission" ? "Permission request" : "Question");
const HIDDEN = "What it would run is hidden here. You can read it at the desk.";
const OUTPUT_HIDDEN = "Any output is hidden here. You can read it at the desk.";

/** ` · <name>` after a label, as text, for an item or request a subagent sent; nothing
 * for the main agent's. */
const byAgent = (name: string | null) =>
  name === null ? nothing : html`<span class="agent"> · ${name}</span>`;

abstract class InteractionsElement extends LitElement {
  #acting = new Set<string>();
  protected message: string | null = null;

  protected async answer(one: Interaction, body: RecordLike, words: string | null = null): Promise<void> {
    if (one.session_id === null || this.#acting.has(one.interaction)) return;
    this.#acting.add(one.interaction);
    this.message = null;
    this.requestUpdate();
    const payload = { session: one.session_id, interaction: one.interaction, ...body };
    try {
      if (gateway()) {
        const outcome = await confirm("turns", "api/answer-phone", payload,
          hidden(one) ? [`Answer “${interactionTitle(one)}” with “${words}”.`, HIDDEN]
            : [`Answer ${interactionTitle(one)}.`]);
        if (outcome.outcome === "accepted") {
          const status = outcome.status.replace(/^\//, "");
          const check = await api("turns", status);
          this.message = check.status === 200 && object(check.data)?.taken === true
            ? null : "The answer was not taken.";
        } else if (outcome.outcome !== "cancelled") {
          this.message = "The answer was not sent.";
        }
      } else {
        const outcome = await api("turns", "api/answer", payload);
        this.message = outcome.status === 200 && object(outcome.data)?.taken === true
          ? null : "The request was no longer open.";
      }
    } finally {
      this.#acting.delete(one.interaction);
      this.requestUpdate();
    }
  }

  protected interaction(one: Interaction, { inline = false, agent = null as string | null } = {}) {
    const open = one.closed_at === null;
    const acts = !gateway() || gatewayActs();
    const fields = questionFields(one.schema);
    const details = hidden(one) ? HIDDEN
      : [one.detail.kind, ...one.detail.locations].filter(Boolean).join(" · ");
    const title = interactionTitle(one);
    return html`<article class=${inline ? "interaction inline" : "interaction"} aria-label=${agent === null ? title : `${title} · ${agent}`}>
      <h3>${title}${byAgent(agent)}</h3>
      ${details ? html`<p class="dim">${details}</p>` : nothing}
      ${one.detail.rawInput !== null ? html`<pre>${one.detail.rawInput}</pre>` : nothing}
      ${!open ? html`<p class="dim">${closedWords(one)}</p>`
        : one.kind === "permission" ? html`<div class="answers" aria-label="Permission options">${acts
          ? this.#options(one).map(({ option, words }) => html`<button type="button" @click=${() => void this.answer(one, { option }, words)}>${words}</button>`)
          : nothing}</div>${acts && hidden(one) && phoneAnswers(one.options).left
            ? html`<p class="dim">Some answers can be chosen only at the desk.</p>` : nothing}`
        : html`<form novalidate @submit=${(event: SubmitEvent) => this.question(event, one, fields)}>
            <div class="fields">${fields.map((field) => this.field(field))}</div>
            ${hasUndrawableRequired(fields)
              ? html`<p class="dim">One required field can't be answered here, so this question can only be declined or cancelled.</p>` : nothing}
            ${acts ? html`<div class="answers">
              ${hasUndrawableRequired(fields) ? nothing
                : html`<button class="primary" type="submit" name="answer" value="accept">Answer</button>`}
              <button type="submit" formnovalidate name="answer" value="decline">Decline</button>
              <button type="submit" formnovalidate name="answer" value="cancel">Cancel request</button>
            </div>` : nothing}
          </form>`}
    </article>`;
  }

  #options(one: Interaction): { option: string; words: string }[] {
    return hidden(one) ? phoneAnswers(one.options).answers
      : one.options.map(({ option, name }) => ({ option, words: name ?? "" }));
  }

  private field(field: QuestionField) {
    const note = field.description ? html`<span class="dim">${field.description}</span>` : nothing;
    if (field.kind === "unsupported") {
      return html`<p class="dim">${field.label} can't be answered here.${note}</p>`;
    }
    if (field.kind === "boolean") return html`<label class="check"><input type="checkbox" name=${field.name}
      ?checked=${field.hasDefault && field.defaultValue === true}>${field.label}${note}</label>`;
    if (field.kind === "enum") return html`<label>${field.label}<select name=${field.name}>
      ${!field.required ? html`<option value="">Choose…</option>` : nothing}
      ${field.options.map((option) => html`<option value=${JSON.stringify(option.value)}
        ?selected=${field.hasDefault && JSON.stringify(option.value) === JSON.stringify(field.defaultValue)}>${option.label}</option>`)}
    </select>${note}</label>`;
    return html`<label>${field.label}<input name=${field.name} type=${field.kind === "number" ? "number" : "text"}
      step=${field.kind === "number" ? (field.integer ? "1" : "any") : nothing}
      value=${field.hasDefault && (typeof field.defaultValue === "string" || typeof field.defaultValue === "number")
        ? String(field.defaultValue) : ""}>${note}</label>`;
  }

  private question(event: SubmitEvent, one: Interaction, fields: QuestionField[]): void {
    event.preventDefault();
    if (!(!gateway() || gatewayActs())) return;
    const submitter = event.submitter as HTMLButtonElement | null;
    const action = submitter?.value ?? "accept";
    if (action !== "accept") {
      void this.answer(one, { action });
      return;
    }
    const form = event.currentTarget as HTMLFormElement;
    const data = new FormData(form);
    const content: RecordLike = {};
    for (const field of fields) {
      if (field.kind === "unsupported") continue;
      if (field.kind === "boolean") content[field.name] = data.has(field.name);
      else {
        const raw = data.get(field.name);
        if (typeof raw !== "string" || raw === "") continue;
        if (field.kind === "number") content[field.name] = Number(raw);
        else if (field.kind === "enum") {
          try { content[field.name] = JSON.parse(raw); } catch { content[field.name] = raw; }
        } else content[field.name] = raw;
      }
    }
    const errors = questionErrors(fields, content);
    if (errors.length > 0) {
      this.message = errors[0];
      this.requestUpdate();
      return;
    }
    void this.answer(one, { action, content: JSON.stringify(content) });
  }
}

const INTERACTION_STYLES = [BASE, css`
  .interaction { border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius); padding: 10px; background: var(--moxi-bg); }
  .interaction h3, .interaction p, .interaction pre { margin: 0 0 6px; }
  .agent { overflow-wrap: anywhere; }
  .interaction h3 .agent { color: var(--moxi-text-dim); font-weight: normal; }
  .answers { display: flex; flex-wrap: wrap; gap: 7px; margin-top: 8px; }
  .fields { display: grid; gap: 8px; }
  .fields label:not(.check) { display: grid; gap: 3px; }
  .fields input:not([type="checkbox"]), .fields select { box-sizing: border-box; width: 100%; min-height: 32px; }
  .check { display: flex; gap: 7px; align-items: center; }
`];

export class SessionsWaiting extends InteractionsElement {
  static styles = [INTERACTION_STYLES, css`
    :host { margin: 0 0 14px; }
    section { border-bottom: 1px solid var(--moxi-border); padding: 0 0 14px; }
    h2 { margin: 0 0 8px; font-size: 16px; }
    ol { list-style: none; display: grid; gap: 8px; margin: 0; padding: 0; }
    .who { margin: 0 0 5px; font-size: 13px; }
  `];

  #interactions: Interaction[] = [];
  #sessions: LiveSession[] = [];
  #stops: (() => void)[] = [];

  connectedCallback(): void {
    super.connectedCallback();
    if (!installed("turns")) return;
    this.#stops.push(subscribe("turns", "interactions", (data) => {
      const parsed = parseInteractions(data);
      if (parsed !== null) { this.#interactions = parsed; this.requestUpdate(); }
    }));
    this.#stops.push(subscribe("turns", "sessions", (data) => {
      const parsed = parseLiveSessions(data);
      if (parsed !== null) { this.#sessions = parsed; this.requestUpdate(); }
    }));
    void this.#read();
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#stops.forEach((stop) => stop());
    this.#stops = [];
  }

  async #read(): Promise<void> {
    const interactionRead = api("turns", "api/interactions");
    const sessionRead = gateway() ? null : api("turns", "api/sessions");
    const [interactions, sessions] = await Promise.all([interactionRead, sessionRead]);
    const parsed = interactions.status === 200 ? parseInteractions(interactions.data) : null;
    if (parsed !== null) this.#interactions = parsed;
    const live = sessions?.status === 200 ? parseLiveSessions(sessions.data) : null;
    if (live !== null) this.#sessions = live;
    this.requestUpdate();
  }

  render() {
    if (!installed("turns") || this.#interactions.length === 0) return nothing;
    const noPhoneActs = gateway() && !gatewayActs();
    return html`<section aria-labelledby="waiting-on-you"><h2 id="waiting-on-you">Waiting on you</h2>
      ${noPhoneActs ? html`<p class="dim">Requests can be shown here, but you can answer them only at the desk.</p>` : nothing}
      <ol>${repeat(this.#interactions, (one) => one.interaction, (one) => {
        const live = this.#sessions.find((row) => row.session_id === one.session_id) ?? null;
        const route = live !== null && one.session_id !== null ? `${live.harness}/${one.session_id}` : null;
        return html`<li><p class="who">${route !== null
          ? html`<a href=${`/m/sessions/${route}`} @click=${(event: MouseEvent) => {
              if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
              event.preventDefault(); navigate("sessions", route);
            }}>${one.session_id}</a>` : one.session_id ?? "Unknown session"}${byAgent(requestAgentName(this.#sessions, one))}</p>${this.interaction(one)}</li>`;
      })}</ol>${this.message ? html`<p class="status" role="status">${this.message}</p>` : nothing}</section>`;
  }
}

export class SessionsChat extends InteractionsElement {
  static styles = [INTERACTION_STYLES, css`
    :host { display: block; margin: 0 0 14px; }
    section { border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius); background: var(--moxi-bg-sunken); overflow: hidden; }
    h2 { margin: 0; padding: 10px 12px; font-size: 16px; border-bottom: 1px solid var(--moxi-border); }
    ol.chat { list-style: none; display: grid; gap: 8px; margin: 0; padding: 10px 12px; max-height: 56vh; overflow-y: auto; }
    .item { max-width: 86%; border-radius: var(--moxi-radius); background: var(--moxi-bg); padding: 8px 10px; }
    .item[data-role="user"] { justify-self: end; }
    .item p, .item pre { margin: 0; }
    .meta { margin-top: 4px; font-size: 12px; color: var(--moxi-text-dim); }
    .interaction.inline { max-width: none; }
    .pickers { display: flex; flex-wrap: wrap; gap: 8px 14px; padding: 8px 12px; border-top: 1px solid var(--moxi-border); }
    .pickers label { display: flex; gap: 6px; align-items: center; }
    .composer { display: grid; gap: 7px; padding: 10px 12px; border-top: 1px solid var(--moxi-border); }
    textarea { box-sizing: border-box; width: 100%; min-height: 68px; resize: vertical; }
    .controls { display: flex; flex-wrap: wrap; gap: 7px; }
    .phone-note, .own-work { margin: 0; padding: 8px 12px; }
    .phone-note { border-top: 1px solid var(--moxi-border); }
  `];

  static properties = { session: { type: String }, harness: { type: String } };
  session = "";
  harness = "";

  #seen = "";
  #chat: Chat | null = null;
  #sessions: LiveSession[] = [];
  #pickers: Picker[] = [];
  #stops: (() => void)[] = [];
  #acting = false;

  connectedCallback(): void {
    super.connectedCallback();
    if (!installed("turns")) return;
    this.#stops.push(subscribe("turns", "chat", (data) => this.#takeChatTopic(data)));
    this.#stops.push(subscribe("turns", "sessions", (data) => {
      const parsed = parseLiveSessions(data);
      if (parsed !== null) {
        const was = this.#sessions.find((row) => row.session_id === this.session);
        const now = parsed.find((row) => row.session_id === this.session);
        this.#sessions = parsed;
        if (now !== undefined && was?.turn_open !== now.turn_open && this.session !== "") {
          void this.#read();
        }
        this.requestUpdate();
      }
    }));
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#stops.forEach((stop) => stop());
    this.#stops = [];
  }

  protected willUpdate(): void {
    if (this.session === this.#seen) return;
    this.#seen = this.session;
    this.#chat = null;
    this.#pickers = [];
    if (this.session !== "" && installed("turns")) void this.#read();
  }

  async #read(): Promise<void> {
    const session = this.session;
    const chatRead = api("turns", `api/chat?session=${encodeURIComponent(session)}`);
    const sessionRead = gateway() ? null : api("turns", "api/sessions");
    const optionRead = gateway() ? null : api("turns", `api/options?session=${encodeURIComponent(session)}`);
    const [chat, sessions, options] = await Promise.all([chatRead, sessionRead, optionRead]);
    if (session !== this.session) return;
    const parsedChat = chat.status === 200 ? parseChat(chat.data) : null;
    if (parsedChat !== null) this.#chat = mergeChat(this.#chat, parsedChat);
    this.message = chatReadNote(parsedChat, this.#chat, this.message);
    const live = sessions?.status === 200 ? parseLiveSessions(sessions.data) : null;
    if (live !== null) this.#sessions = live;
    const pickers = options?.status === 200 ? parseOptions(options.data) : null;
    if (pickers !== null) this.#pickers = pickers;
    this.requestUpdate();
  }

  #takeChatTopic(data: unknown): void {
    if (!Array.isArray(data)) return;
    for (const value of data) {
      const parsed = parseChat(value);
      if (parsed !== null && parsed.session === this.session) this.#chat = mergeChat(this.#chat, parsed);
    }
    this.requestUpdate();
  }

  async #message(event: SubmitEvent): Promise<void> {
    event.preventDefault();
    const form = event.currentTarget as HTMLFormElement;
    const text = new FormData(form).get("message");
    const action = (event.submitter as HTMLButtonElement | null)?.value ?? "send";
    if (typeof text !== "string" || text.trim() === "" || this.#acting) return;
    this.#acting = true;
    this.message = null;
    this.requestUpdate();
    const answer = await api("turns", `api/${action}`, { session: this.session, text });
    this.#acting = false;
    const state = answer.status === 200 ? object(answer.data)?.state : null;
    if (answer.status === 200 && state !== "failed") {
      // Text typed while this one was being sent is the next message, and stays.
      if (new FormData(form).get("message") === text) form.reset();
    } else if (action === "send" && state === "failed") {
      this.message = "That message was not steered. Use Next turn to send it again.";
    } else this.message = "The message was not sent.";
    this.requestUpdate();
  }

  async #act(action: "cancel" | "release", turnId: string | null): Promise<void> {
    if (this.#acting) return;
    this.#acting = true;
    this.message = null;
    this.requestUpdate();
    const body = action === "release" ? { session: this.session, turn_id: turnId } : { session: this.session };
    const answer = await api("turns", `api/${action}`, body);
    this.#acting = false;
    const data = answer.status === 200 ? object(answer.data) : null;
    const done = action === "cancel" ? data?.result === "sent" : data?.taken === true;
    if (!done) this.message = action === "cancel" ? "The turn was not cancelled." : "The wait was not released.";
    this.requestUpdate();
  }

  async #setPicker(picker: Picker, value: string, select?: HTMLSelectElement): Promise<void> {
    const answer = await api("turns", "api/options/set", {
      session: this.session, config_id: picker.id, value,
    });
    if (answer.status !== 200 || object(answer.data)?.taken !== true) {
      this.message = `${picker.name} was not changed.`;
      if (select) select.value = JSON.stringify(picker.currentValue);
    } else {
      let parsed: Json = value;
      try { parsed = JSON.parse(value); } catch { /* a plain value stays a string */ }
      picker.currentValue = parsed;
    }
    this.requestUpdate();
  }

  #item(item: ChatItem, agents: readonly AgentTitle[]) {
    if (item.interaction !== null) {
      return this.interaction(item.interaction,
        { inline: true, agent: agentName(agents, item.interaction.agent_id) });
    }
    const by = byAgent(agentName(agents, item.agent_id));
    const label = item.kind === "message" ? item.role ?? "message"
      : gateway() && item.kind === "tool" ? callWords(item.tool_kind) : item.title ?? item.kind;
    const state = [item.state, item.status, item.delivery].filter(Boolean).join(" · ");
    if (item.kind === "thought" || item.collapsed === true) {
      return html`<li class="item" data-role=${item.role ?? nothing} data-kind=${item.kind}>
        <details><summary>${label === "message" ? "Thought" : label}${by}</summary>
        <pre>${item.text ?? ""}</pre></details>
        ${state ? html`<p class="meta">${state}</p>` : nothing}</li>`;
    }
    const plan = item.plan !== null ? planEntries(item.plan) : null;
    if (item.kind === "plan" || plan !== null) {
      return html`<li class="item" data-role=${item.role ?? nothing} data-kind=${item.kind}>
        <p class="dim">${label}${by}</p>
        ${plan !== null ? html`<ol class="plan">${plan.map((entry) => html`<li>${entry.content}
          ${entry.status ? html`<span class="dim"> · ${entry.status}</span>` : nothing}</li>`)}</ol>`
          : html`<pre>${item.plan ?? ""}</pre>`}
        ${state ? html`<p class="meta">${state}</p>` : nothing}</li>`;
    }
    if (gateway() && item.kind === "tool") {
      // Whatever a turns sends of the call's input or output, the phone draws none of it.
      return html`<li class="item" data-role=${item.role ?? nothing} data-kind=${item.kind}>
        <p class="dim">${label}${by}</p>
        ${mayHaveOutput(item.status) ? html`<p class="dim">${OUTPUT_HIDDEN}</p>` : nothing}
        ${state ? html`<p class="meta">${state}</p>` : nothing}</li>`;
    }
    const content = item.whole_content ?? item.content;
    const blocks = content !== null ? toolBlocks(content) : null;
    const plain = item.text ?? content
      ?? (item.input !== null ? prettyJson(item.input) : null) ?? item.reason ?? "";
    return html`<li class="item" data-role=${item.role ?? nothing} data-kind=${item.kind}>
      <p class="dim">${label}${by}</p>
      ${blocks !== null ? blocks.map((block) => block.kind === "diff"
        ? html`<div class="diff">${block.path ? html`<p class="dim">${block.path}</p>` : nothing}
            ${block.oldText ? html`<pre class="old">${block.oldText}</pre>` : nothing}
            ${block.newText ? html`<pre class="new">${block.newText}</pre>` : nothing}</div>`
        : html`<pre>${block.text}</pre>`)
        : html`<pre>${plain}</pre>`}
      ${item.kind === "tool" && item.input !== null && blocks !== null
        ? html`<pre>${prettyJson(item.input)}</pre>` : nothing}
      ${state ? html`<p class="meta">${state}</p>` : nothing}
    </li>`;
  }

  render() {
    if (!installed("turns") || this.session === "") return nothing;
    const live = this.#sessions.find((row) => row.session_id === this.session) ?? null;
    const items = this.#chat?.items ?? [];
    if (items.length === 0 && !(live?.capabilities.includes("chat") ?? false)) return nothing;
    const acts = actVisibility(live, items, this.#chat?.turn_self_started ?? false);
    const openInteractions = items.filter((item) => item.interaction?.closed_at === null).length;
    const noPhoneActs = gateway() && !gatewayActs() && openInteractions > 0;
    return html`<section aria-labelledby="live-chat"><h2 id="live-chat">Live chat</h2>
      <ol class="chat" aria-label="Live chat, oldest first">${items.length
        ? repeat(items, (item) => item.id, (item) => this.#item(item, live?.agents ?? []))
        : html`<li class="dim">No live chat yet.</li>`}</ol>
      ${noPhoneActs ? html`<p class="phone-note dim">Requests can be shown here, but you can answer them only at the desk.</p>` : nothing}
      ${acts.release ? html`<p class="own-work dim">The agent started work on its own, and Moxi can't see that work end.</p>` : nothing}
      ${this.#pickers.length ? html`<div class="pickers" aria-label="Session options">${this.#pickers.map((picker) => html`<label>${picker.name}
        <select @change=${(event: Event) => void this.#setPicker(picker, (event.target as HTMLSelectElement).value, event.target as HTMLSelectElement)}>
          ${picker.options.map((option) => html`<option value=${JSON.stringify(option.value)}
            ?selected=${JSON.stringify(option.value) === JSON.stringify(picker.currentValue)}>${option.name}</option>`)}
        </select></label>`)}</div>` : nothing}
      ${!gateway() && acts.send ? html`<form class="composer" @submit=${(event: SubmitEvent) => void this.#message(event)}>
        <label>Message<textarea name="message" required></textarea></label>
        <div class="controls">
          <button class="primary" type="submit" value="send" ?disabled=${this.#acting}>Send</button>
          ${acts.next ? html`<button type="submit" value="next" ?disabled=${this.#acting}>Next turn</button>` : nothing}
          ${acts.interrupt ? html`<button type="submit" value="interrupt" ?disabled=${this.#acting}>Interrupt</button>` : nothing}
          ${acts.cancel ? html`<button class="danger" type="button" ?disabled=${this.#acting}
            @click=${() => void this.#act("cancel", null)}>Cancel</button>` : nothing}
          ${acts.release ? html`<button type="button" ?disabled=${this.#acting}
            @click=${() => void this.#act("release", acts.turnId)}>Release</button>` : nothing}
        </div>
        ${acts.release ? html`<p class="dim">Cancel asks the agent to stop. Release only ends Moxi's wait; it does not stop the agent's work.</p>` : nothing}
      </form>` : nothing}
      ${this.message ? html`<p class="status" role="status">${this.message}</p>` : nothing}
    </section>`;
  }
}

if (!customElements.get("moxi-sessions-waiting")) customElements.define("moxi-sessions-waiting", SessionsWaiting);
if (!customElements.get("moxi-sessions-chat")) customElements.define("moxi-sessions-chat", SessionsChat);
