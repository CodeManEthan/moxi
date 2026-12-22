// Placing a module's blocks into an element of a page: each in a card the page makes, one
// after the other in the order given, with one more try for a script that gave no element
// and `<module>'s <name> could not be shown.` for one that still fails. The page root's
// `data-reading` mark counts the whole placing, the fetch that asks why a script failed
// among it, so a test that waits on the mark sees every block placed or refused.

import { components, place, readLater } from "/m/ui/client.js";

import { placeOnceMore, scriptFailure } from "./place-model.ts";

/** A block to place: its module, its component name and its title. */
export interface Block {
  module: string;
  name: string;
  title: string;
}

export interface Placement {
  /** Whether this placing is still the one shown; when it turns false, the rest is left
   * out and anything placed is taken away. */
  current: () => boolean;
  /** Makes the card for `block`, holding `host`, the element the block is placed in. */
  card: (block: Block, host: HTMLElement) => HTMLElement;
  /** Told when one block has ended its placing, placed or refused. */
  ended?: (block: Block) => void;
}

/** Places `blocks` at the end of `area`, each in its card. Settles true once every block has
 * ended its placing, false when the placing stopped being current first. */
export function placeBlocks(area: Element, blocks: readonly Block[], how: Placement): Promise<boolean> {
  return new Promise((resolve) => {
    readLater(async () => {
      let done = false;
      try {
        done = await placeAll(area, blocks, how);
      } finally {
        resolve(done);
      }
    }, 0);
  });
}

async function placeAll(area: Element, blocks: readonly Block[], how: Placement): Promise<boolean> {
  for (const block of blocks) {
    if (!how.current()) return false;
    const host = document.createElement("div");
    area.append(how.card(block, host));
    // A script that gave no element and answers fine gets one more try; one with no
    // script declared has nothing to fetch again.
    const url = components(block.module).find((comp) => comp.name === block.name)?.url;
    const load = await placeOnceMore(() => place(host, block.module, block.name),
                                     async () => (url === undefined ? "no script" : await scriptFailure(block.module, url)),
                                     how.current);
    if (load === null) return false;
    if (!("placed" in load)) {
      const line = document.createElement("p");
      line.className = "small warn";
      line.textContent = `${block.module}'s ${block.name} could not be shown.`;
      host.append(line);
    }
    how.ended?.(block);
  }
  return true;
}
