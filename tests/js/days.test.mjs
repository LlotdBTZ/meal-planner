// This week: picking a day for a meal saves straight away and moves the meal under
// that day's heading; the copied list's plan ("Mon: Tacos") follows. A failed save
// puts the meal back.
import assert from "node:assert/strict";
import { test } from "node:test";
import { FakeElement, loadApp } from "./harness.mjs";

const SAVED = { ok: true, status: 204, redirected: false, url: "http://meals/week/day/1" };
const LOGGED_OUT = { ok: true, status: 200, redirected: true, url: "http://meals/login?next=%2Fweek" };

/** A meal row as week.html renders it: li > form[data-day] > select, plus its name. */
function meal(id, name, day) {
  const select = new FakeElement({ value: day });
  select.dataset.saved = day;
  const form = new FakeElement({ attrs: { "data-day": "" }, children: { select } });
  form.action = `/week/day/${id}?next=/week`;
  const li = new FakeElement({ tag: "li", children: { form } });
  li.nameEl = new FakeElement({ text: name });
  return { li, select, name };
}

/** A day group (key "" = no day yet) whose meal names are read from its live list. */
function group(key, short, meals) {
  const ul = new FakeElement({ nodes: meals.map((m) => m.li) });
  const g = new FakeElement({ attrs: { "data-day-group": key }, children: { ul }, hidden: !meals.length });
  g.dataset.dayGroup = key;
  g.dataset.short = short;
  g.querySelectorAll = (sel) => (sel === ".meal-name" ? ul.childNodes.map((li) => li.nameEl) : []);
  return g;
}

function weekPage(fetchResult) {
  const tacos = meal(1, "Tacos", "0");
  const soup = meal(2, "Soup", "");
  const groups = [group("0", "Mon", [tacos]), group("2", "Wed", []), group("", "No day", [soup])];
  const area = new FakeElement({ value: "Mon: Tacos\nNo day: Soup\n\nProduce\nonion" });
  area.dataset.plan = "Mon: Tacos\nNo day: Soup";
  const aisle = new FakeElement({
    children: { h3: new FakeElement({ text: "Produce" }) },
    all: { '.check[aria-checked="false"] .line': [new FakeElement({ text: "onion" })] },
  });
  const toast = new FakeElement({ hidden: true });
  const calls = [];
  const location = { pathname: "/week", search: "", href: "" };
  const elements = { "[data-notes-text]": area, "[data-toast]": toast };
  for (const g of groups) elements[`[data-day-group="${g.dataset.dayGroup}"]`] = g;
  const page = loadApp({
    elements,
    all: { "[data-day-group]": groups, ".aisle": [aisle] },
    fetch: async (url) => { calls.push(url); return fetchResult(); },
    location,
  });
  const pick = (m, day) => { m.select.value = day; return page.document.dispatch("change", m.select); };
  return { ...page, tacos, soup, groups, area, toast, calls, location, pick };
}

const names = (g) => g.querySelectorAll(".meal-name").map((n) => n.textContent);

test("picking a day saves it and moves the meal under that day", async () => {
  const { pick, soup, groups: [mon, wed, none], area, calls, toast, flush } = weekPage(() => SAVED);
  await pick(soup, "2");
  await flush();
  assert.deepEqual(calls, ["/week/day/2?next=/week"]);
  assert.deepEqual(names(wed), ["Soup"]);
  assert.equal(wed.hidden, false, "Wednesday shows now it has a meal");
  assert.equal(none.hidden, true, "No day yet hides once it's empty");
  assert.equal(mon.hidden, false);
  assert.equal(soup.select.focused, true, "focus stays on the picker after the move");
  assert.equal(soup.select.dataset.saved, "2");
  assert.equal(area.value, "Mon: Tacos\nWed: Soup\n\nProduce\nonion");
  assert.equal(toast.hidden, true);
});

test("taking every meal off its day drops the plan from the copied list", async () => {
  const { pick, tacos, groups: [mon, , none], area, flush } = weekPage(() => SAVED);
  await pick(tacos, "");
  await flush();
  assert.equal(mon.hidden, true);
  assert.deepEqual(names(none), ["Soup", "Tacos"]);
  assert.equal(area.value, "Produce\nonion");
});

test("a failed save puts the meal back and says so", async () => {
  const { pick, soup, groups: [, wed, none], area, toast, flush } = weekPage(() => {
    throw new TypeError("Load failed");
  });
  await pick(soup, "2");
  await flush();
  assert.deepEqual(names(none), ["Soup"]);
  assert.equal(none.hidden, false);
  assert.equal(wed.hidden, true);
  assert.equal(soup.select.value, "", "the picker shows the saved day again");
  assert.equal(area.value, "Mon: Tacos\nNo day: Soup\n\nProduce\nonion");
  assert.match(toast.textContent, /Couldn't save that/);
});

test("a save after the login expired goes to the login page", async () => {
  const { pick, soup, location, flush } = weekPage(() => LOGGED_OUT);
  await pick(soup, "2");
  await flush();
  assert.equal(location.href, "/login?next=%2Fweek");
  assert.equal(soup.select.value, "");
});

test("other changes on the page are left alone", async () => {
  const { document, calls, flush } = weekPage(() => SAVED);
  await document.dispatch("change", new FakeElement({ value: "x" }));
  await flush();
  assert.deepEqual(calls, []);
});
