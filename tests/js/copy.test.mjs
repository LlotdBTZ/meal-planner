// This week: Copy list (design 6.6). Driven by a click on the button, as in the
// browser, so the tests don't depend on how app.js arranges its functions.
import assert from "node:assert/strict";
import { test } from "node:test";
import { FakeElement, loadApp } from "./harness.mjs";

const LIST = "Produce\n1½ onion\nSpices\nsalt";

function weekPage({ text = LIST, navigator = {}, window = {}, execCommand } = {}) {
  const area = new FakeElement({ value: text, attrs: { class: "visually-hidden", "aria-hidden": "true" } });
  const toast = new FakeElement({ hidden: true });
  const copy = new FakeElement({ selectors: ["[data-copy]"], attrs: { class: "primary wide" } });
  const page = loadApp({
    elements: { "[data-notes-text]": area, "[data-toast]": toast, "[data-copy]": copy },
    navigator,
    window,
    execCommand,
  });
  const click = async () => {
    await page.document.dispatch("click", copy);
    await page.flush();
  };
  return { ...page, area, toast, copy, click };
}

test("Copy uses the clipboard API on https:// and says so", async () => {
  let copied = null;
  const clipboard = { writeText: async (t) => { copied = t; } };
  const { click, toast } = weekPage({ navigator: { clipboard } });
  await click();
  assert.equal(copied, LIST);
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
  assert.equal(area.classList.contains("visually-hidden"), false);
  assert.equal(area.hasAttribute("aria-hidden"), false);
  assert.equal(area.selected, true);
  assert.equal(toast.textContent, "Couldn't copy automatically. Select the text above and copy it.");
});

test("with everything ticked there's nothing to copy", async () => {
  let called = false;
  const clipboard = { writeText: async () => { called = true; } };
  const { click, toast } = weekPage({ text: "", navigator: { clipboard } });
  await click();
  assert.equal(called, false);
  assert.equal(toast.textContent, "Nothing to copy. Everything is ticked.");
});
