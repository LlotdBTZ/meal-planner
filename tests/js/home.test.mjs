// Recipes: search filters the cards as you type (design 6.1).
import assert from "node:assert/strict";
import { test } from "node:test";
import { FakeElement, loadApp } from "./harness.mjs";

const NAMES = ["Birria Tacos", "Chicken Curry", "Chicken Pot Pie Bake", "Fish Tacos"];

/** The Recipes page as home.html renders it; `q` is the search it was loaded with. */
function homePage({ q = "" } = {}) {
  const cards = NAMES.map((name) => {
    const card = new FakeElement({ hidden: Boolean(q) && !name.toLowerCase().includes(q.toLowerCase()) });
    card.dataset.searchName = name;
    return card;
  });
  const form = new FakeElement();
  const input = new FakeElement({ value: q });
  input.form = form;
  const head = new FakeElement({ text: q ? "Results" : "Your recipes" });
  const none = new FakeElement({ hidden: true });
  const noneText = new FakeElement();
  const status = new FakeElement();
  const urls = [];
  const page = loadApp({
    elements: {
      "[data-search-input]": input,
      "[data-results-head]": head,
      "[data-no-match]": none,
      "[data-no-match-text]": noneText,
      "[data-search-status]": status,
    },
    all: { "[data-search-name]": cards },
    window: { history: { replaceState: (_state, _title, url) => urls.push(url) } },
  });
  const type = async (text) => { input.value = text; await input.dispatch("input"); };
  const shown = () => cards.filter((c) => !c.hidden).map((c) => c.dataset.searchName);
  return { ...page, cards, form, input, head, none, noneText, status, urls, type, shown };
}

test("typing filters the cards by name, ignoring case", async () => {
  const page = homePage();
  await page.type("taco");
  assert.deepEqual(page.shown(), ["Birria Tacos", "Fish Tacos"]);
  await page.type("CHICKEN");
  assert.deepEqual(page.shown(), ["Chicken Curry", "Chicken Pot Pie Bake"]);
  assert.equal(page.head.textContent, "Results");
  assert.equal(page.status.textContent, "2 recipes");
});

test("widening a search brings cards back, even ones the server had hidden", async () => {
  const page = homePage({ q: "curry" });
  assert.deepEqual(page.shown(), ["Chicken Curry"]);
  await page.type("chicken");
  assert.deepEqual(page.shown(), ["Chicken Curry", "Chicken Pot Pie Bake"]);
});

test("clearing the box shows everything again", async () => {
  const page = homePage({ q: "curry" });
  await page.type("  ");
  assert.deepEqual(page.shown(), NAMES);
  assert.equal(page.head.textContent, "Your recipes");
  assert.equal(page.status.textContent, "");
  assert.equal(page.urls.at(-1), "/");
});

test("no match: the message names the search and the heading hides", async () => {
  const page = homePage();
  await page.type("lasagna");
  assert.deepEqual(page.shown(), []);
  assert.equal(page.none.hidden, false);
  assert.equal(page.noneText.textContent, "No recipes match “lasagna”");
  assert.equal(page.head.hidden, true);
  assert.equal(page.status.textContent, "No recipes");
  await page.type("fish");
  assert.equal(page.none.hidden, true);
  assert.equal(page.head.hidden, false);
  assert.equal(page.status.textContent, "1 recipe");
});

test("the address keeps the search, so refresh and Back still work", async () => {
  const page = homePage();
  await page.type("pot pie");
  assert.equal(page.urls.at(-1), "/?q=pot%20pie");
});

test("pressing Search filters in place instead of reloading", async () => {
  const page = homePage();
  page.input.value = "fish";
  const event = await page.form.dispatch("submit");
  assert.equal(event.defaultPrevented, true);
  assert.deepEqual(page.shown(), ["Fish Tacos"]);
  assert.equal(page.input.blurred, true, "the keyboard goes away");
});
