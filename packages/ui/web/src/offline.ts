// The offline page, /offline.js. The gateway's worker shows the page in place of one it
// couldn't load, its root saying which case it saw and when the gateway last answered.
// It sits in the gate pages' frame, says so, and tries again every 30 seconds while it
// is visible, or at a tap.

import { dim } from "./gate-model.ts";
import { LAST_ANSWERED, lastAnswered, offlineLines } from "./gateway-model.ts";
import { el, frame, show, style } from "./gateway-page.ts";
import { times } from "./times.ts";
import { offlineInfo, RETRY_MS } from "./worker-model.ts";

/** The line under Try again. */
export const RETRY_LINE = "Tries again every 30 seconds while this page is open.";

/** The page's last line. */
export const KEPT_LINE = "Nothing from Moxi is kept on this phone, so its pages show again when it answers.";

/** The facts row of `key` and `value`, between its rules. */
function facts(key: string, value: string): HTMLElement {
  const box = el("div", undefined, "facts");
  const row = el("div");
  row.append(el("span", key, "k"), el("span", value, "f"));
  box.append(row);
  return box;
}

style();
const main = document.getElementById("moxi-offline");
if (main !== null) {
  frame(main, "Offline");
  const { reach, last } = offlineInfo(document.documentElement.dataset);
  const say = el("div", undefined, "say-box");
  show(say, offlineLines(reach, location.hostname));
  main.append(say);
  const when = lastAnswered(last, times);
  if (when !== null) main.append(facts(LAST_ANSWERED, when));
  const again = el("button", "Try again", "go");
  again.type = "button";
  again.addEventListener("click", () => location.reload());
  const under = el("div", undefined, "under");
  show(under, [dim(RETRY_LINE)]);
  const after = el("div", undefined, "after");
  show(after, [dim(KEPT_LINE)]);
  main.append(again, under, after);
  setInterval(() => {
    if (document.visibilityState === "visible") location.reload();
  }, RETRY_MS);
}
