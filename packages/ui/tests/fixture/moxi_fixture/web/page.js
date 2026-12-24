// The fixture's panel, <moxi-fixture-page>: its count and note from its topics, one fixed
// moment in the shell's time settings, a read, an act, a confirmed act, its own inline tag,
// and a link back to the modules view. On the
// gateway it hides the two desk-only acts and shows the phone's confirmed act instead.
// At `kit` and under it, it is the kit's test page instead: a list in the kit's frame, a
// pane that reads each item with the Markdown reader, the list keys, the pop-out, toasts
// with and without an action, a sheet that confirms a change the page runs, and every
// icon of the set beside its name.
// Plain DOM, so it needs no build.
import {
  api, confirm, confirmRun, gateway, ICON_NAMES, inWindow, listKeys, navigate, place, popOut, setAddress, subscribe,
  times, toast,
} from "/m/ui/client.js";

/** The kit page's items: each one's name and the Markdown its pane reads. */
const KIT_ITEMS = ["atlas", "kestrel", "billing-export", "builder-1", "ledger", "harbour", "compass", "lantern"];

function kitText(name) {
  return [
    "---", `name: ${name}`, "description: Front matter the reader leaves out.", "---",
    `# ${name}`, "", `What **${name}** tells agents, with \`inline code\` and a [link](https://example.com).`, "",
    "<script>window.__ran = true</script> <img src=x onerror=\"window.__ran = true\"> stays text.", "",
    "## When to use", "", "- one", "- two", "  - nested", "", "## Steps", "", "1. read", "2. write", "",
    "```toml", "[item]", `name = "${name}"`, "```", "", "### Notes", "", "> A quoted line.", "",
    "| key | value |", "|---|--:|", "| width | 432 |", "",
    ...Array.from({ length: 30 }, (_, at) => `Line ${at + 1} of the long tail.`),
  ].join("\n");
}

const kitSheet = new CSSStyleSheet();
kitSheet.replaceSync(`
  * { box-sizing: border-box; }
  :host { display: block; color: var(--moxi-text); font-family: var(--moxi-font-sans); font-size: 14px; }
  .tools { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 10px; }
  input { height: 30px; padding: 0 10px; border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius);
          background: var(--moxi-bg-raised); color: var(--moxi-text); font: inherit; }
  .keys { margin: 0 0 10px; color: var(--moxi-text-dim); font-size: 13px; }
  .items { display: grid; grid-template-columns: 1fr 1fr; gap: 4px 24px; }
  moxi-ui-frame[open] .items { grid-template-columns: 1fr; }
  .item { display: block; width: 100%; padding: 8px 10px; border: 0; border-radius: var(--moxi-radius);
          background: none; color: var(--moxi-text); font: inherit; text-align: left; cursor: pointer; }
  .item[aria-current="true"] { background: var(--moxi-selected-soft); }
  .head { display: flex; flex-wrap: wrap; gap: 8px; align-items: baseline; margin-bottom: 12px; }
  .head h2 { flex: 1; margin: 0; font-size: 20px; }
  button.act { font: inherit; padding: 2px 10px; border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius);
               background: var(--moxi-bg); color: var(--moxi-text); cursor: pointer; }
  .margin h3 { margin: 0 0 4px; font-size: 13px; color: var(--moxi-text-dim); }
  .icons h2 { margin: 24px 0 8px; font-size: 15px; }
  .icons ul { display: grid; grid-template-columns: repeat(auto-fill, minmax(112px, 1fr)); gap: 8px;
              margin: 0; padding: 0; list-style: none; }
  .icons li { display: flex; align-items: center; gap: 8px; min-width: 0; padding: 8px 10px;
              border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius); font-size: 13px; }
`);

// The moment the panel shows, through `times`, so a test reads which zone and clock drew it.
const MADE = "2026-11-08T14:03:09Z";

const sheet = new CSSStyleSheet();
sheet.replaceSync(`
  * { box-sizing: border-box; }
  :host { display: block; color: var(--moxi-text); font-family: var(--moxi-font-sans); }
  h2 { margin: 0 0 var(--moxi-gap); color: var(--moxi-accent); }
  p { margin: 0 0 var(--moxi-gap); overflow-wrap: anywhere; }
  button { font: inherit; padding: 4px 10px; border: 1px solid var(--moxi-border);
           border-radius: var(--moxi-radius); background: var(--moxi-bg-raised);
           color: var(--moxi-text); }
  .row { display: flex; flex-wrap: wrap; gap: var(--moxi-gap); margin-bottom: var(--moxi-gap); }
`);

function line(root, testid, text) {
  const p = document.createElement("p");
  p.dataset.testid = testid;
  p.textContent = text;
  root.append(p);
  return p;
}

function button(row, text, onclick) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = text;
  b.addEventListener("click", onclick);
  row.append(b);
  return b;
}

class FixturePage extends HTMLElement {
  connectedCallback() {
    const route = this.getAttribute("route") ?? "";
    if (route === "kit" || route.startsWith("kit/")) {
      if (this.shadowRoot === null) this.buildKit(route);
      return;
    }
    if (this.shadowRoot === null) this.build();
    this.unsubscribe = [
      subscribe("fixture", "count", (value) => { this.count.textContent = `Count: ${value.n}`; }),
      subscribe("fixture", "note", (value) => { this.note.textContent = `Note: ${value.text}`; }),
    ];
  }

  disconnectedCallback() {
    for (const end of this.unsubscribe ?? []) end();
    this.unsubscribe = [];
    this.keys?.stop();
  }

  buildKit(route) {
    const root = this.attachShadow({ mode: "open" });
    root.adoptedStyleSheets = [kitSheet];
    window.__kit = { actions: [], closes: 0 };
    const frame = document.createElement("moxi-ui-frame");
    frame.setAttribute("back", "Fixture");
    frame.addEventListener("moxi-pane-close", (event) => {
      window.__kit.closes += 1;
      if (window.__kit.keepOpen) {
        event.preventDefault();
        return;
      }
      this.picked = null;
      this.drawList();
      setAddress("fixture", "kit");
    });
    const list = document.createElement("div");
    const tools = document.createElement("div");
    tools.className = "tools";
    const find = document.createElement("input");
    find.type = "search";
    find.placeholder = "Find";
    find.setAttribute("aria-label", "Find");
    tools.append(find);
    const raise = (text, action) => { toast(text, action); };
    button(tools, "Toast", () => raise("Saved `kestrel`."));
    button(tools, "Toast with Undo", () => raise("Turned off `atlas` for one harness.",
      { label: "Undo", run: () => window.__kit.actions.push("Undo") }));
    button(tools, "Toast with Show", () => raise("builder-1 asks a question.",
      { label: "Show", run: () => window.__kit.actions.push("Show") }));
    const keyLine = document.createElement("p");
    keyLine.className = "keys";
    const items = document.createElement("div");
    items.className = "items";
    const icons = document.createElement("section");
    icons.className = "icons";
    icons.setAttribute("aria-labelledby", "kit-icons");
    const iconsHead = document.createElement("h2");
    iconsHead.id = "kit-icons";
    iconsHead.textContent = "Icons";
    const iconList = document.createElement("ul");
    iconList.append(...ICON_NAMES.map((name) => {
      const cell = document.createElement("li");
      cell.dataset.icon = name;
      const icon = document.createElement("moxi-ui-icon");
      icon.setAttribute("name", name);
      cell.append(icon, name);
      return cell;
    }));
    icons.append(iconsHead, iconList);
    list.append(tools, keyLine, items, icons);
    const pane = document.createElement("div");
    pane.slot = "pane";
    frame.append(list, pane);
    root.append(frame);
    this.frame = frame;
    this.items = items;
    this.pane = pane;
    this.picked = null;
    const at = /^kit\/item\/(.+)$/.exec(route);
    const named = at === null ? null : decodeURIComponent(at[1]);
    if (named !== null && KIT_ITEMS.includes(named)) this.pick(named, null);
    else this.drawList();
    const index = () => KIT_ITEMS.indexOf(this.picked ?? "");
    const by = (step) => {
      const at = index();
      const next = at < 0 ? 0 : Math.min(KIT_ITEMS.length - 1, Math.max(0, at + step));
      this.pick(KIT_ITEMS[next], null);
    };
    this.keys = listKeys({
      next: () => by(1),
      previous: () => by(-1),
      read: () => { if (this.picked === null) this.pick(KIT_ITEMS[0], null); else this.pane.querySelector("h2")?.focus(); },
      popOut: () => { if (this.picked !== null) this.popped = popOut("fixture", `kit/item/${this.picked}`); },
      find: () => find.focus(),
      close: () => frame.requestClose(),
    });
    keyLine.textContent = this.keys.line;
    keyLine.hidden = this.keys.line === "";
  }

  drawList() {
    if (this.items.childElementCount === 0) {
      this.items.replaceChildren(...KIT_ITEMS.map((name) => {
        const item = document.createElement("button");
        item.type = "button";
        item.className = "item";
        item.dataset.name = name;
        item.textContent = name;
        item.addEventListener("click", () => this.pick(name, item));
        return item;
      }));
    }
    for (const item of this.items.children) item.setAttribute("aria-current", String(item.dataset.name === this.picked));
  }

  pick(name, from) {
    this.picked = name;
    this.drawList();
    this.frame.setAttribute("label", name);
    const head = document.createElement("div");
    head.className = "head";
    const title = document.createElement("h2");
    title.textContent = name;
    title.tabIndex = -1;
    head.append(title);
    if (!inWindow()) {
      button(head, "Pop out", () => { this.popped = popOut("fixture", `kit/item/${name}`); });
      button(head, "Replace…", async () => {
        const outcome = await confirmRun({
          title: `Replace ${name}`, label: "Replace the file",
          lines: ["Your edit moves to a kept copy.", { text: "model = a", mark: "removed" },
                  { text: "model = b", mark: "added" }],
        }, async () => name);
        window.__kit.actions.push(`replace ${outcome.outcome}`);
      });
      button(head, "Close", () => this.frame.requestClose());
      for (const act of head.querySelectorAll("button")) act.className = "act";
    }
    const reader = document.createElement("moxi-ui-markdown");
    reader.setAttribute("show-contents", "");
    reader.text = kitText(name);
    const margin = document.createElement("section");
    margin.slot = "margin";
    margin.className = "margin";
    const files = document.createElement("h3");
    files.textContent = "Files";
    margin.append(files, `SKILL.md, 2 KB`);
    reader.append(margin);
    this.pane.replaceChildren(head, reader);
    this.frame.show(from);
    if (!inWindow()) setAddress("fixture", `kit/item/${name}`);
  }

  build() {
    const root = this.attachShadow({ mode: "open" });
    root.adoptedStyleSheets = [sheet];
    const title = document.createElement("h2");
    title.textContent = "Fixture";
    root.append(title);
    line(root, "route", `Route: ${this.getAttribute("route") ?? ""}`);
    this.count = line(root, "count", "Count: …");
    this.note = line(root, "note", "Note: …");
    line(root, "made", `Made ${times.moment(MADE)}`);
    this.summary = line(root, "summary", "");
    this.status = line(root, "status", "");
    const row = document.createElement("div");
    row.className = "row";
    root.append(row);
    const said = (outcome) =>
      `confirm: ${outcome.outcome} ${outcome.status ?? outcome.text ?? ""}`.trim();
    if (gateway()) {
      button(row, "Phone add", async () => {
        const outcome = await confirm("fixture", "api/phone-act", { by: 1 },
                                      ["Adds one to the fixture's count, from the phone."]);
        this.status.textContent = said(outcome);
      });
    } else {
      button(row, "Add one", async () => {
        const answer = await api("fixture", "api/add", { by: 1 });
        this.status.textContent = `add: ${answer.status}`;
      });
      button(row, "Confirmed add", async () => {
        const outcome = await confirm("fixture", "api/confirm", { by: 1 },
                                      ["Adds one to the fixture's count."]);
        this.status.textContent = said(outcome);
      });
    }
    button(row, "Read", async () => {
      const answer = await api("fixture", "api/summary");
      this.status.textContent = `summary: ${answer.status}`;
      if (answer.data) this.summary.textContent = `Summary: ${answer.data.count} ${answer.data.note}`;
    });
    button(row, "Modules", () => navigate("ui", "modules"));
    const tags = document.createElement("div");
    tags.className = "row";
    root.append(tags);
    place(tags, "fixture", "tag", { label: "on the page" });
  }
}

if (!customElements.get("moxi-fixture-page")) customElements.define("moxi-fixture-page", FixturePage);
