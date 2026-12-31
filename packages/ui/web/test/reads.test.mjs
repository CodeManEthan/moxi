import assert from "node:assert/strict";
import test from "node:test";

import { PageSentence, READS_ONLY, readsParts, sentenceOf, within } from "../src/reads-model.ts";

/** A node of a made-up document: its parent, and for a shadow root its host. */
const node = (parentNode = null, host = undefined) => ({ parentNode, ...(host ? { host } : {}) });

test("an element is within the page placed when it is the page or under it, through shadow roots", () => {
  const panel = node();
  const page = node(panel);
  const root = node(null, page);
  const inner = node(root);
  const nested = node(null, inner);
  const deep = node(nested);
  assert.equal(within(page, page), true);
  assert.equal(within(inner, page), true);
  assert.equal(within(deep, page), true);
  assert.equal(within(panel, page), false);
  // An element of no page, and one taken out of it, are not.
  assert.equal(within(node(), page), false);
  assert.equal(within(null, page), false);
});

test("a sentence is a string with words in it, trimmed", () => {
  assert.equal(sentenceOf("  Launch at the desk. "), "Launch at the desk.");
  assert.equal(sentenceOf(""), null);
  assert.equal(sentenceOf("   "), null);
  assert.equal(sentenceOf(null), null);
  assert.equal(sentenceOf(3), null);
});

test("the shell keeps a sentence only from the page it placed last, or one inside it", () => {
  let changes = 0;
  const sentence = new PageSentence(() => { changes += 1; });
  const left = node();
  const leftInner = node(node(null, left));
  const page = node();
  const inner = node(node(null, node(node(null, page))));
  // Before any page is held, nothing is taken.
  sentence.take(page, "Early.");
  assert.equal(sentence.text, null);
  sentence.hold(left);
  sentence.take(leftInner, "The page left behind.");
  assert.equal(sentence.text, "The page left behind.");
  // The panel changes: the sentence goes with it, and the page left behind marks nothing.
  sentence.hold(page);
  assert.equal(sentence.text, null);
  sentence.take(leftInner, "Late.");
  sentence.take(left, "Late.");
  assert.equal(sentence.text, null);
  // An element that isn't connected to the page marks nothing either.
  sentence.take(node(), "Loose.");
  assert.equal(sentence.text, null);
  sentence.take(inner, "Read the rest at the desk.");
  assert.equal(sentence.text, "Read the rest at the desk.");
  // The page itself, while it connects, before it is in the document.
  sentence.take(page, "From the page.");
  assert.equal(sentence.text, "From the page.");
  const before = changes;
  sentence.take(page, "From the page.");
  assert.equal(changes, before, "the same sentence again changes nothing");
  // null takes it away.
  sentence.take(inner, null);
  assert.equal(sentence.text, null);
  sentence.take(page, "Again.");
  sentence.hold(null);
  assert.equal(sentence.text, null);
  sentence.take(page, "After the panel emptied.");
  assert.equal(sentence.text, null);
});

test("the line shows its words, then the page's sentence; with neither nothing shows", () => {
  assert.deepEqual(readsParts(true, null), [{ line: "reads", text: READS_ONLY }]);
  assert.deepEqual(readsParts(true, "Launch at the desk."), [
    { line: "reads", text: "This phone reads only here." },
    { line: "sentence", text: "Launch at the desk." },
  ]);
  assert.deepEqual(readsParts(false, "Launch at the desk."), [{ line: "sentence", text: "Launch at the desk." }]);
  assert.deepEqual(readsParts(false, null), []);
});
