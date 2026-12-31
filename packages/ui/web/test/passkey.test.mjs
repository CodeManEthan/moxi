import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  computer, NAME_EMPTY, NO_PASSKEYS, PAIR_EXPIRED, pairRefusal, pairSecond, pairStart, removed, SIGNIN_REFUSED,
  signedOut, statusLines,
} from "../src/gate-model.ts";
import { CSS } from "../src/gateway-page.ts";
import { GATE_PAGES, gatePage } from "../gen.mjs";
import {
  creationOptions, credentialJson, defaultName, freshN, fromB64url, passkeyFailure, requestOptions, toB64url,
} from "../src/passkey.ts";

const bytes = (...values) => new Uint8Array(values);

test("base64url both ways, padded or not, and nothing else", () => {
  assert.equal(toB64url(bytes(0xfb, 0xff, 0xbf)), "-_-_");
  assert.equal(toB64url(bytes(1, 2).buffer), "AQI");
  assert.deepEqual(new Uint8Array(fromB64url("AQI")), bytes(1, 2));
  assert.deepEqual(new Uint8Array(fromB64url("AQI=")), bytes(1, 2));
  assert.deepEqual(new Uint8Array(fromB64url("-_-_")), bytes(0xfb, 0xff, 0xbf));
  for (const bad of ["a+b", "a/b", "a b", 7, null]) assert.throws(() => fromB64url(bad), TypeError, String(bad));
});

test("the gateway's options become what navigator.credentials takes", () => {
  const create = creationOptions({
    rp: { name: "Moxi", id: "moxi.example.com" }, user: { id: "AQI", name: "phone", displayName: "phone" },
    challenge: "AwQ", pubKeyCredParams: [{ type: "public-key", alg: -7 }], timeout: 120000,
    excludeCredentials: [{ type: "public-key", id: "BQY" }],
    authenticatorSelection: { residentKey: "required", userVerification: "required" }, attestation: "none",
  });
  assert.deepEqual(new Uint8Array(create.challenge), bytes(3, 4));
  assert.deepEqual(new Uint8Array(create.user.id), bytes(1, 2));
  assert.equal(create.user.name, "phone");
  assert.deepEqual(new Uint8Array(create.excludeCredentials[0].id), bytes(5, 6));
  assert.equal(create.authenticatorSelection.userVerification, "required");
  assert.equal("excludeCredentials" in creationOptions({ challenge: "", user: { id: "" } }), false);

  const get = requestOptions({ rpId: "moxi.example.com", challenge: "AwQ", allowCredentials: [], userVerification: "required" });
  assert.deepEqual(new Uint8Array(get.challenge), bytes(3, 4));
  assert.deepEqual(get.allowCredentials, []);
  assert.equal(get.userVerification, "required");
});

test("a new passkey and an assertion become WebAuthn's JSON", () => {
  const made = credentialJson({
    id: "AQI", rawId: bytes(1, 2).buffer, type: "public-key", authenticatorAttachment: "platform",
    getClientExtensionResults: () => ({ credProps: { rk: true } }),
    response: { clientDataJSON: bytes(7).buffer, attestationObject: bytes(8, 9).buffer, getTransports: () => ["internal"] },
  });
  assert.deepEqual(made, {
    id: "AQI", rawId: "AQI", type: "public-key", authenticatorAttachment: "platform",
    clientExtensionResults: { credProps: { rk: true } },
    response: { clientDataJSON: "Bw", attestationObject: "CAk", transports: ["internal"] },
  });
  const asserted = credentialJson({
    id: "AQI", rawId: bytes(1, 2).buffer, type: "public-key", authenticatorAttachment: null,
    response: { clientDataJSON: bytes(7).buffer, authenticatorData: bytes(10).buffer, signature: bytes(11).buffer,
                userHandle: bytes(12).buffer },
  });
  assert.deepEqual(asserted.response, { clientDataJSON: "Bw", authenticatorData: "Cg", signature: "Cw", userHandle: "DA" });
  assert.deepEqual(asserted.clientExtensionResults, {});
  const noHandle = credentialJson({
    id: "x", rawId: bytes(1).buffer, type: "public-key",
    response: { clientDataJSON: bytes(7).buffer, authenticatorData: bytes(10).buffer, signature: bytes(11).buffer, userHandle: null },
  });
  assert.equal("userHandle" in noHandle.response, false);
});

test("a phone suggests its model, else what its browser says it is", () => {
  assert.equal(defaultName("Mozilla/5.0 (Linux; Android 10; K)", "Pixel 9a"), "Pixel 9a");
  assert.equal(defaultName("Mozilla/5.0 (Linux; Android 10; K)", "  "), "Android phone");
  assert.equal(defaultName("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)"), "iPhone");
  assert.equal(defaultName("Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X)"), "iPad");
  assert.equal(defaultName("Mozilla/5.0 (X11; Linux x86_64)"), "Phone");
  assert.equal(defaultName("", "m".repeat(80)).length, 64);
});

const text = (lines) => lines.map((line) => `${line.weight}: ${line.text}`);

test("the computer is a tailnet name's first label, and any other host whole", () => {
  assert.equal(computer("brightwater.tail1234.ts.net"), "brightwater");
  assert.equal(computer("Brightwater.Tail1234.TS.NET"), "brightwater");
  assert.equal(computer("brightwater.tail1234.ts.net."), "brightwater");
  assert.equal(computer("moxi.example.com"), "moxi.example.com");
  assert.equal(computer("gw.moxi.test"), "gw.moxi.test");
  assert.equal(computer("100.64.0.7"), "100.64.0.7");
  assert.equal(computer("ts.net.example.com"), "ts.net.example.com");
});

test("no answer, a 503 and any other status each say their lines, the reason heavy", () => {
  assert.deepEqual(text(statusLines(0, "brightwater.tail1234.ts.net")),
                   ["heavy: No answer from the computer.", "plain: Check that it's awake, then try again."]);
  assert.deepEqual(text(statusLines(503, "brightwater.tail1234.ts.net")),
                   ["heavy: Moxi on brightwater has no address for phones right now.",
                    "plain: Settings › ui at the desk says why."]);
  assert.deepEqual(text(statusLines(503, "moxi.example.com")),
                   ["heavy: Moxi on moxi.example.com has no address for phones right now.",
                    "plain: Settings › ui at the desk says why."]);
  for (const status of [400, 404, 409, 500, 502]) {
    assert.deepEqual(text(statusLines(status, "h")), [`heavy: The computer answered ${status}.`]);
  }
  assert.deepEqual(text(statusLines(503, "brightwater.tail1234.ts.net", "unread")),
                   ["heavy: Moxi on brightwater can't read its list of phones right now.",
                    "plain: Try again in a moment."]);
  assert.deepEqual(statusLines(503, "h", "other"), statusLines(503, "h"));
  assert.deepEqual(statusLines(500, "h", "unread"), statusLines(500, "h"));
  for (const step of ["begin", "finish"]) {
    assert.deepEqual(pairRefusal(step, 503, "h", "unread"),
                     { lines: statusLines(503, "h", "unread"), ends: false });
  }
  for (const step of ["begin", "finish"]) {
    for (const status of [0, 200, 404, 500, 503]) {
      assert.deepEqual(pairRefusal(step, status, "h"), { lines: statusLines(status, "h"), ends: false });
    }
  }
});

test("the pairing page's screens say the drawing's words, the computer named", () => {
  const first = pairStart("brightwater.tail1234.ts.net");
  assert.deepEqual(text(first.say), ["plain: Pair this phone with Moxi on brightwater."]);
  assert.deepEqual(text(first.after), [
    "dim: Next, this phone makes a passkey, so signing in later is one tap and an unlock.",
    "dim: It will read Moxi's pages. It cannot launch, send or change a setting."]);
  assert.deepEqual(text(PAIR_EXPIRED), [
    "heavy: This pairing link no longer works.",
    "plain: A link works once, for two minutes, and not after the page is reloaded.",
    "dim: Make a new one at the desk: Settings › ui › Pair a phone. Then scan it with this phone."]);
  const passkey = pairSecond("pocket", true);
  assert.deepEqual(text(passkey.say), ["plain: The link is good. Name: pocket."]);
  assert.equal(passkey.button, "Create a passkey");
  assert.deepEqual(text(passkey.after), ["dim: Unlock the phone when it asks. Finish within two minutes."]);
  const plainPair = pairSecond("pocket", false);
  assert.deepEqual(text(plainPair.say), ["plain: The link is good. Name: pocket.",
                                         "plain: This browser can't make a passkey on this phone."]);
  assert.equal(plainPair.button, "Pair without a passkey");
  assert.deepEqual(text(plainPair.after), [
    "dim: Without a passkey, this phone signs in again only by pairing again at the desk. Finish within two minutes."]);
  assert.deepEqual(text(NAME_EMPTY), ["heavy: Give the phone a name."]);
});

test("each answer of the pairing table has its words, and only a dead end leaves no button", () => {
  assert.deepEqual(pairRefusal("begin", 403, "h"), { lines: PAIR_EXPIRED, ends: true });
  assert.deepEqual(text(pairRefusal("begin", 400, "h").lines), ["heavy: A name is 1 to 64 characters on one line."]);
  assert.equal(pairRefusal("begin", 400, "h").ends, false);
  assert.deepEqual(text(pairRefusal("finish", 403, "h").lines), [
    "heavy: This pairing wasn't accepted.",
    "plain: It took longer than two minutes, or the passkey didn't check out.",
    "dim: Make a new link at the desk: Settings › ui › Pair a phone."]);
  assert.equal(pairRefusal("finish", 403, "h").ends, true);
  assert.deepEqual(text(pairRefusal("finish", 409, "h").lines), [
    "heavy: Moxi keeps at most 20 phones.",
    "plain: Remove one at the desk, in Settings › ui, then pair again."]);
  assert.equal(pairRefusal("finish", 409, "h").ends, true);
  // A begin's 409 and a finish's 400 are no rows of the table.
  assert.deepEqual(pairRefusal("begin", 409, "h"), { lines: statusLines(409, "h"), ends: false });
  assert.deepEqual(pairRefusal("finish", 400, "h"), { lines: statusLines(400, "h"), ends: false });
});

test("the sign-in page's screens say the drawing's words, the computer named", () => {
  const out = signedOut("brightwater.tail1234.ts.net");
  assert.deepEqual(text(out.say), ["plain: This phone is signed out of Moxi on brightwater."]);
  assert.equal(out.button, "Sign in with a passkey");
  const pairedWithout = "dim: Paired without a passkey? Pair again at the desk: Settings › ui › Pair a phone.";
  assert.deepEqual(text(out.after), ["dim: A sign-in lasts 7 days, or 12 hours without a visit.", pairedWithout]);
  assert.deepEqual(text(removed("brightwater.tail1234.ts.net")), [
    "heavy: This phone was removed at the desk.",
    "plain: Moxi on brightwater no longer takes its passkey. Nothing from Moxi is kept on this phone.",
    "dim: To read Moxi here again, pair it again at the desk: Settings › ui › Pair a phone."]);
  assert.deepEqual(text(SIGNIN_REFUSED.say), [
    "heavy: Moxi didn't take this phone's passkey.",
    "plain: The phone may have been removed at the desk, or Moxi's address changed since it paired."]);
  assert.equal(SIGNIN_REFUSED.button, "Try again");
  assert.deepEqual(text(SIGNIN_REFUSED.after), [
    "dim: If it still fails, pair again at the desk: Settings › ui › Pair a phone."]);
  assert.deepEqual(text(NO_PASSKEYS), ["heavy: This browser has no passkeys here.", pairedWithout]);
});

test("a prompt that threw says why in today's words", () => {
  assert.match(passkeyFailure({ name: "NotAllowedError" }), /No passkey was used/);
  assert.match(passkeyFailure(new Error("x")), /failed/);
});

test("each gate page gets a theme colour per scheme, the default theme's bg", () => {
  const tokens = JSON.parse(readFileSync(new URL("../tokens.json", import.meta.url), "utf8"));
  const [{ light, dark }] = Object.values(tokens.$themes);
  const bg = tokens.bg.$extensions.moxi.sets;
  assert.deepEqual(GATE_PAGES, ["offline.html", "pair.html", "signin.html"]);
  for (const page of GATE_PAGES) {
    const source = readFileSync(new URL(`../${page}`, import.meta.url), "utf8");
    const built = gatePage(source, tokens, page);
    assert.ok(built.includes(`<meta name="theme-color" media="(prefers-color-scheme: light)" content="${bg[light]}">\n`
      + `<meta name="theme-color" media="(prefers-color-scheme: dark)" content="${bg[dark]}">\n`), page);
    assert.doesNotMatch(built, /<!-- theme-color -->/);
    assert.doesNotMatch(built, /<h1/);
  }
  assert.throws(() => gatePage("<head></head>", tokens), /theme-color/);
  assert.throws(() => gatePage("<!-- theme-color -->\n<!-- theme-color -->\n", tokens), /once/);
});

test("a fresh n is 16 hex digits", () => {
  assert.match(freshN(), /^[0-9a-f]{16}$/);
  assert.equal(freshN((b) => b.fill(0xab)), "ab".repeat(8));
});

test("the pages' colours are tokens.json's, the default theme's light set's and dark set's", () => {
  const tokens = JSON.parse(readFileSync(new URL("../tokens.json", import.meta.url), "utf8"));
  const pairs = [...CSS.matchAll(/light-dark\((#[0-9a-f]{6}), (#[0-9a-f]{6})\)/g)];
  assert.ok(pairs.length >= 7);
  // Every colour in the sheet is a pair; none is written another way.
  assert.equal(CSS.match(/#[0-9a-f]{3,8}\b/g).length, pairs.length * 2);
  for (const name of ["bg", "bg-raised", "border-strong", "text", "text-dim", "accent", "on-accent"]) {
    const values = tokens[name].$extensions.moxi.sets;
    assert.ok(CSS.includes(`light-dark(${values["plain-day"]}, ${values["plain-night"]})`), name);
  }
  // A problem is said in heavy words: no rule of the sheet takes the error colour.
  assert.doesNotMatch(CSS, /\.problem/);
  assert.match(CSS, /:root \{ color-scheme: light dark; \}/);
  const [first] = Object.values(tokens.$themes);
  assert.deepEqual(first, { light: "plain-day", dark: "plain-night" });
});

test("the pages load their scripts from their own paths and hold no inline script or style", () => {
  for (const [page, script] of [["offline.html", "/offline.js"], ["pair.html", "/pair.js"], ["signin.html", "/signin.js"]]) {
    const text = readFileSync(new URL(`../${page}`, import.meta.url), "utf8");
    const scripts = [...text.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)];
    assert.equal(scripts.length, 1, page);
    assert.match(scripts[0][1], new RegExp(`src="${script.replace(".", "\\.")}"`), page);
    assert.equal(scripts[0][2], "", page);
    assert.doesNotMatch(text, /<style|\sstyle=|\son[a-z]+=/i, page);
  }
});
