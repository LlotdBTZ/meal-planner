// This week: Copy list (design 6.6). Driven by a click on the button, as in the
// browser, so the tests don't depend on how app.js arranges its functions. The text
// is built from the page when Copy is tapped; app.js is the only place that builds it.
import assert from "node:assert/strict";
import { test } from "node:test";
import { FakeElement, loadApp } from "./harness.mjs";

const UNTICKED = '.check[aria-checked="false"] .line';

/** One section of the grocery list as week.html renders it; `ticked` lines start ticked. */
function aisle(name, lines, ticked = []) {
  const checks = lines.map((text) => new FakeElement({
    attrs: { "aria-checked": String(ticked.includes(text)) },
    children: { ".line": new FakeElement({ text: `  ${text}\n` }) }, // template whitespace
  }));
  const el = new FakeElement({ children: { h3: new FakeElement({ text: name }) } });
  // like the browser, the selector only finds lines that aren't ticked right now
  el.querySelectorAll = (sel) => (sel === UNTICKED
    ? checks.filter((c) => c.getAttribute("aria-checked") === "false").map((c) => c.querySelector(".line"))
    : []);
  el.checks = checks;
  return el;
}

const SECTIONS = () => [aisle("Produce", ["1½ onion", "6 cloves garlic"]), aisle("Spices", ["salt"])];
const LIST = "Produce\n- 1½ onion\n- 6 cloves garlic\n\nSpices\n- salt";

function weekPage({ aisles = SECTIONS(), navigator = {}, window = {}, execCommand } = {}) {
  const area = new FakeElement({ attrs: { class: "visually-hidden", "aria-hidden": "true" } });
  const toast = new FakeElement({ hidden: true });
  const copy = new FakeElement({ selectors: ["[data-copy]"], attrs: { class: "primary wide" } });
  const page = loadApp({
    elements: { "[data-notes-text]": area, "[data-toast]": toast, "[data-copy]": copy },
    all: { ".aisle": aisles },
    navigator,
    window,
    execCommand,
  });
  const click = async () => {
    await page.document.dispatch("click", copy);
    await page.flush();
  };
  return { ...page, area, toast, copy, aisles, click };
}

/** A clipboard that records what was copied (last copy in `.text`). */
function fakeClipboard() {
  const clip = { text: null, writeText: async (t) => { clip.text = t; } };
  return clip;
}

test("Copy uses the clipboard API on https:// and says so", async () => {
  const clipboard = fakeClipboard();
  const { click, toast } = weekPage({ navigator: { clipboard } });
  await click();
  assert.equal(clipboard.text, LIST);
  assert.equal(toast.hidden, false);
  assert.equal(toast.textContent, "Copied. Paste it into Notes.");
});

test("Copy falls back to execCommand on plain http://", async () => {
  const { click, toast } = weekPage({ window: { isSecureContext: false }, execCommand: () => true });
  await click();
  assert.equal(toast.textContent, "Copied. Paste it into Notes.");
});

test("when copying fails, the list is shown to select by hand", async () => {
  const { click, toast, area } = weekPage({ window: { isSecureContext: false }, execCommand: () => false });
  await click();
  assert.equal(area.value, LIST);
  assert.equal(area.classList.contains("visually-hidden"), false);
  assert.equal(area.hasAttribute("aria-hidden"), false);
  assert.equal(area.selected, true);
  assert.equal(toast.textContent, "Couldn't copy automatically. Select the text above and copy it.");
});

test("ticked lines are left out and a section with nothing left is dropped", async () => {
  const clipboard = fakeClipboard();
  const aisles = [
    aisle("Produce", ["1½ onion", "6 cloves garlic"], ["1½ onion"]),
    aisle("Meat & Seafood", ["2 lb beef chuck"], ["2 lb beef chuck"]),
    aisle("Other", ["1 mystery"]),
  ];
  const { click, app } = weekPage({ aisles, navigator: { clipboard } });
  await click();
  assert.equal(clipboard.text, "Produce\n- 6 cloves garlic\n\nOther\n- 1 mystery");
  // a tick made after the page loaded counts too
  app.setTicked(aisles[2].checks[0], true);
  await click();
  assert.equal(clipboard.text, "Produce\n- 6 cloves garlic");
});

test("Share sends the same text as Copy, with no title or link", async () => {
  let shared = null;
  const share = new FakeElement({ selectors: ["[data-share]"] });
  const page = loadApp({
    elements: { "[data-share]": share, "[data-copy]": new FakeElement(), "[data-toast]": new FakeElement() },
    all: { ".aisle": SECTIONS() },
    navigator: { share: async (data) => { shared = data; } },
  });
  await page.document.dispatch("click", share);
  await page.flush();
  // (made inside app.js's sandbox, so compare the fields, not the object)
  assert.deepEqual(Object.keys(shared), ["text"]);
  assert.equal(shared.text, LIST);
});

test("with everything ticked there's nothing to copy", async () => {
  const clipboard = fakeClipboard();
  const { click, toast } = weekPage({ aisles: [aisle("Spices", ["salt"], ["salt"])], navigator: { clipboard } });
  await click();
  assert.equal(clipboard.text, null);
  assert.equal(toast.textContent, "Nothing to copy. Everything is ticked.");
});
