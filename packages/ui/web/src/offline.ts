// The offline page, /offline.js. The gateway's worker shows the page in place of one it
// couldn't load, its root saying which case it saw and when the gateway last answered.
// It sits in the gate pages' frame, says so, and tries again every 30 seconds while it
// is visible, or at a tap.

import { dim } from "./gate-model.ts";
import { offlineLines } from "./gateway-model.ts";
import { el, frame, show, style } from "./gateway-page.ts";
import { times } from "./times.ts";
import { offlineInfo, RETRY_MS } from "./worker-model.ts";

/** The line under Try again. */
export const RETRY_LINE = "Tries again every 30 seconds while this page is open.";

style();
const main = document.getElementById("moxi-offline");
if (main !== null) {
  frame(main, "Offline");
  const { reach, last } = offlineInfo(document.documentElement.dataset);
  const say = el("div", undefined, "say-box");
  show(say, offlineLines(reach, location.hostname, last, times));
  const again = el("button", "Try again", "go");
  again.type = "button";
  again.addEventListener("click", () => location.reload());
  const after = el("div", undefined, "after");
  show(after, [dim(RETRY_LINE)]);
  main.append(say, again, after);
  setInterval(() => {
    if (document.visibilityState === "visible") location.reload();
  }, RETRY_MS);
}
