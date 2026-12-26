// The fixture's panel, <moxi-fixture-page>: its count and note from its topics, one fixed
// moment in the shell's time settings, a read, an act, a confirmed act, its own inline tag,
// and a link back to the modules view. On the
// gateway it hides the two desk-only acts and shows the phone's confirmed act instead.
// At `kit` and under it, it is the kit's test page instead: a list in the kit's frame, a
// pane that reads each item with the Markdown reader, the list keys, the pop-out, toasts
// with and without an action, a sheet that confirms a change the page runs, every
// icon of the set beside its name, a boxed table of rows that open, one row for each
// state a row's mark takes, an empty section and a failure and a waiting notice, drawn
// with kitStyles.
// Plain DOM, so it needs no build.
import {
  api, confirm, confirmRun, gateway, ICON_NAMES, inWindow, kitStyles, listKeys, navigate, place, popOut, setAddress,
  subscribe, times, toast,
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

/** The kit table's rows: one for each state a row's mark takes, in two groups. Each is its
 * name, its mark's state, its state word, its group, when it was last active, a count, and
 * for one the problem line and for one an act of its own in a cell. */
const KIT_GROUPS = [
  { name: "Working now", rows: [
    { name: "atlas", state: "running", word: "working", where: "desk", at: "2 min ago", count: 12, act: "Refresh" },
    { name: "kestrel", state: "scheduled", word: "on schedule", where: "desk", at: "09:00 each day", count: 3 },
    { name: "billing-export", state: "yours", word: "waiting on you: a question", where: "lab", at: "10:58",
      count: 2, need: true },
  ] },
  { name: "Earlier", rows: [
    { name: "ledger", state: "idle", word: "idle", where: "desk", at: "1 h ago", count: 0 },
    { name: "harbour", state: "held", word: "held", where: "lab", at: "yesterday", count: 5 },
    { name: "compass", state: "off", word: "ended", where: "lab", at: "3 days ago", count: 1 },
    { name: "lantern", state: "done", word: "done", where: "desk", at: "10:42", count: 8 },
    { name: "builder-1", state: "failed", word: "failed", where: "lab", at: "11:03", count: 4,
      note: "The last read failed: the store is held by another shell." },
  ] },
];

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
  .pieces { margin-top: 24px; }
  .pieces .moxi-section { margin-bottom: 24px; }
  .notices { display: grid; gap: 8px; }
  .kit-table { --moxi-row-columns: minmax(0, 2fr) minmax(0, 2fr) minmax(0, 1fr) minmax(0, 1.4fr) 80px 104px; }
  @container (max-width: 959px) {
    .kit-table { --moxi-row-columns: minmax(0, 2fr) minmax(0, 2fr) minmax(0, 1.4fr) 80px 104px; }
    .kit-table .c-where { display: none; }
  }
  .opened-text { margin: 0; color: var(--moxi-text-dim); font-size: 13px; }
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
    root.adoptedStyleSheets = [kitStyles, kitSheet];
    window.__kit = { actions: [], closes: 0, toggles: [], cellActs: [] };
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
    for (const toastButton of tools.querySelectorAll("button")) toastButton.className = "moxi-button";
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
    list.append(tools, keyLine, items, icons, this.buildPieces());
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

  /** The kit's table, empty state and notices, each a section of kitStyles. */
  buildPieces() {
    const pieces = document.createElement("div");
    pieces.className = "pieces";
    const section = (id, icon, title, count) => {
      const part = document.createElement("section");
      part.className = "moxi-section";
      part.setAttribute("aria-labelledby", id);
      const head = document.createElement("div");
      head.className = "moxi-section-head";
      const h2 = document.createElement("h2");
      h2.id = id;
      const glyph = document.createElement("moxi-ui-icon");
      glyph.setAttribute("name", icon);
      h2.append(glyph, title);
      head.append(h2);
      if (count !== undefined) {
        const chip = document.createElement("span");
        chip.className = "moxi-chip moxi-count";
        chip.textContent = String(count);
        head.append(chip);
      }
      part.append(head);
      pieces.append(part);
      return { part, head };
    };

    const rows = KIT_GROUPS.flatMap((group) => group.rows);
    const { part: tablePart, head: tableHead } = section("kit-table", "session", "Table", rows.length);
    const note = document.createElement("span");
    note.className = "moxi-note";
    note.textContent = "One row for each state a row's mark takes.";
    tableHead.append(note);
    const box = document.createElement("div");
    box.className = "moxi-box";
    const table = document.createElement("div");
    table.className = "moxi-table kit-table";
    table.setAttribute("role", "table");
    table.setAttribute("aria-labelledby", "kit-table");
    const labels = document.createElement("div");
    labels.className = "moxi-labels";
    labels.setAttribute("role", "row");
    const COLUMNS = [["Name", "c-name"], ["State", "c-state"], ["Group", "c-where"], ["Last active", "c-at"],
                     ["Count", "c-count moxi-num"], ["Act", "c-act"]];
    for (const [label, cls] of COLUMNS) {
      const header = document.createElement("div");
      header.setAttribute("role", "columnheader");
      header.className = cls;
      header.textContent = label;
      labels.append(header);
    }
    const chevronHeader = document.createElement("div");
    chevronHeader.setAttribute("role", "columnheader");
    const hidden = document.createElement("span");
    hidden.className = "moxi-visually-hidden";
    hidden.textContent = "Open";
    chevronHeader.append(hidden);
    labels.append(chevronHeader);
    table.append(labels);
    const cell = (cls, label, ...content) => {
      const node = document.createElement("div");
      node.slot = "cell";
      node.setAttribute("role", "cell");
      node.className = cls;
      if (label !== null) node.dataset.label = label;
      node.append(...content);
      return node;
    };
    for (const group of KIT_GROUPS) {
      const heading = document.createElement("div");
      heading.className = "moxi-group";
      heading.setAttribute("role", "row");
      const headingCell = document.createElement("div");
      headingCell.setAttribute("role", "cell");
      const glyph = document.createElement("moxi-ui-icon");
      glyph.setAttribute("name", "project");
      const chip = document.createElement("span");
      chip.className = "moxi-chip moxi-count";
      chip.textContent = String(group.rows.length);
      headingCell.append(glyph, group.name, chip);
      heading.append(headingCell);
      table.append(heading);
      for (const item of group.rows) {
        const row = document.createElement("moxi-ui-row");
        row.setAttribute("layout", "table");
        row.setAttribute("toggles", "");
        row.setAttribute("name", item.name);
        row.dataset.name = item.name;
        if (item.note) row.setAttribute("note", item.note);
        const mark = document.createElement("moxi-ui-mark");
        mark.setAttribute("plain", "");
        mark.setAttribute("state", item.state);
        const word = document.createElement("span");
        word.textContent = item.word;
        if (item.need) word.className = "moxi-need";
        const state = document.createElement("span");
        state.className = "moxi-state";
        state.append(mark, word);
        const act = [];
        if (item.act) {
          const press = document.createElement("button");
          press.type = "button";
          press.className = "moxi-button moxi-small";
          press.textContent = item.act;
          press.addEventListener("click", () => window.__kit.cellActs.push(`${item.act} ${item.name}`));
          act.push(press);
        }
        const name = document.createElement("span");
        name.textContent = item.name;
        if (item.need) name.className = "moxi-need";
        row.append(cell("c-name", null, name), cell("c-state", "State", state), cell("c-where", "Group", item.where),
                   cell("c-at", "Last active", item.at), cell("c-count moxi-num", "Count", String(item.count)),
                   cell("c-act", null, ...act));
        const opened = document.createElement("p");
        opened.className = "opened-text";
        opened.textContent = `${item.name}: what the row opens, in place under its line.`;
        row.append(opened);
        table.append(row);
      }
    }
    table.addEventListener("moxi-row-toggle", (event) => {
      const row = event.target;
      window.__kit.toggles.push(row.dataset.name);
      row.toggleAttribute("open");
    });
    box.append(table);
    tablePart.append(box);

    const { part: emptyPart } = section("kit-empty", "service", "Empty");
    const empty = document.createElement("moxi-ui-empty");
    empty.setAttribute("icon", "service");
    empty.setAttribute("line", "No services yet");
    empty.setAttribute("detail", "A module's services show here once one of them runs.");
    const start = document.createElement("button");
    start.type = "button";
    start.slot = "act";
    start.className = "moxi-button";
    const startIcon = document.createElement("moxi-ui-icon");
    startIcon.setAttribute("name", "start");
    start.append(startIcon, "Start one");
    empty.append(start);
    emptyPart.append(empty);

    const { part: noticePart } = section("kit-notices", "problem", "Notices");
    const notices = document.createElement("div");
    notices.className = "notices";
    const failure = document.createElement("moxi-ui-notice");
    failure.setAttribute("kind", "failure");
    failure.setAttribute("summary", "3 reads failed: the store is held");
    failure.setAttribute("cause", "Another shell holds the store. Close it, then read again.");
    failure.setAttribute("more", "Show the 3 reads");
    const reads = document.createElement("ul");
    reads.slot = "detail";
    for (const read of ["sessions: the store is held", "usage: the store is held", "comms: the store is held"]) {
      const li = document.createElement("li");
      li.textContent = read;
      reads.append(li);
    }
    failure.append(reads);
    const waiting = document.createElement("moxi-ui-notice");
    waiting.setAttribute("kind", "waiting");
    waiting.setAttribute("summary", "billing-export waits on you: a question");
    waiting.setAttribute("cause", "Answer it to let the run go on.");
    notices.append(failure, waiting);
    noticePart.append(notices);
    return pieces;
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
