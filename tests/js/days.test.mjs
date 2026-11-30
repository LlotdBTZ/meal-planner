// This week: picking a day for a meal saves straight away and moves the meal under
// that day's heading; the copied list's plan ("Mon: Tacos") follows. A failed save
// puts the meal back.
import assert from "node:assert/strict";
import { test } from "node:test";
import { FakeElement, loadApp } from "./harness.mjs";

const SAVED = { ok: true, status: 204, redirected: false, url: "http://meals/week/day/1" };
const LOGGED_OUT = { ok: true, status: 200, redirected: true, url: "http://meals/login?next=%2Fweek" };
const GONE = { ok: false, status: 404, redirected: false, url: "http://meals/week/day/1" };
const BROKEN = { ok: false, status: 500, redirected: false, url: "http://meals/week/day/1" };

/** A meal row as week.html renders it: li[data-rank] > form[data-day] > select, + name. */
function meal(id, name, day, rank) {
  const select = new FakeElement({ value: day });
  select.dataset.saved = day;
  const form = new FakeElement({ attrs: { "data-day": "" }, children: { select } });
  form.action = `/week/day/${id}?next=/week`;
  const nameEl = new FakeElement({ text: name });
  const li = new FakeElement({ tag: "li", children: { form, ".meal-name": nameEl } });
  li.dataset.rank = String(rank);
  li.nameEl = nameEl;
  return { li, select, name };
}

/** A day group (key "" = no day yet) whose meal names are read from its live list. */
function group(key, short, heading, meals) {
  const ul = new FakeElement({ nodes: meals.map((m) => m.li) });
  const h3 = new FakeElement({ text: heading });
  const g = new FakeElement({ attrs: { "data-day-group": key }, children: { ul, h3 }, hidden: !meals.length });
  g.dataset.dayGroup = key;
  g.dataset.short = short;
  g.querySelectorAll = (sel) => (sel === ".meal-name" ? ul.childNodes.map((li) => li.nameEl) : []);
  return g;
}

/** A fetch whose answers the test controls, one call at a time. */
function controlledFetch() {
  const calls = [];
  const fetch = (url, opts) => new Promise((resolve, reject) => {
    calls.push({ url, day: opts.body.data.get("day"), resolve, reject });
  });
  return { fetch, calls };
}

function weekPage(fetch, { unticked = ["onion"], meat = [] } = {}) {
  const tacos = meal(1, "Tacos", "0", 1);
  const soup = meal(2, "Soup", "", 0);
  const curry = meal(3, "Curry", "2", 2);
  const groups = [
    group("0", "Mon", "Monday", [tacos]),
    group("2", "Wed", "Wednesday", [curry]),
    group("4", "Fri", "Friday", []),
    group("", "No day", "No day yet", [soup]),
  ];
  const area = new FakeElement({ value: "" });
  area.dataset.plan = "Mon: Tacos\nWed: Curry\nNo day: Soup";
  const aisle = new FakeElement({
    children: { h3: new FakeElement({ text: "Produce" }) },
    all: { '.check[aria-checked="false"] .line': unticked.map((text) => new FakeElement({ text })) },
  });
  const meatAisle = new FakeElement({
    children: { h3: new FakeElement({ text: "Meat & Seafood" }) },
    all: { '.check[aria-checked="false"] .line': meat.map((text) => new FakeElement({ text })) },
  });
  const toast = new FakeElement({ hidden: true });
  const setButtons = [new FakeElement(), new FakeElement()];
  const location = { pathname: "/week", search: "", href: "" };
  const elements = { "[data-notes-text]": area, "[data-toast]": toast };
  for (const g of groups) elements[`[data-day-group="${g.dataset.dayGroup}"]`] = g;
  const page = loadApp({
    elements,
    all: { "[data-day-group]": groups, ".aisle": [aisle, meatAisle],"[data-day-set]": setButtons },
    fetch,
    location,
  });
  // like a browser: the picker has focus while its value changes
  const pick = (m, day) => {
    page.document.activeElement = m.select;
    m.select.value = day;
    return page.document.dispatch("change", m.select);
  };
  /** The last input was a key press (true) or a tap/click (false). */
  const input = (keyboard) => page.document.dispatch(keyboard ? "keydown" : "pointerdown", page.document.body);
  return { ...page, tacos, soup, curry, groups, area, toast, location, pick, input, setButtons };
}

const names = (g) => g.querySelectorAll(".meal-name").map((n) => n.textContent);

test("the Set buttons are hidden: a day saves as soon as it's picked", () => {
  const { setButtons } = weekPage(async () => SAVED);
  assert.ok(setButtons.every((b) => b.hidden));
});

test("picking a day saves it, moves the meal under that day, and says so", async () => {
  const { fetch, calls } = controlledFetch();
  const { pick, input, soup, groups: [mon, wed, , none], area, toast, flush } = weekPage(fetch);
  await input(true);
  pick(soup, "2");
  await flush();
  assert.deepEqual(calls.map((c) => [c.url, c.day]), [["/week/day/2?next=/week", "2"]]);
  // moved straight away, in its place by order added (Soup was added before Curry)
  assert.deepEqual(names(wed), ["Soup", "Curry"]);
  assert.equal(wed.hidden, false);
  assert.equal(none.hidden, true, "No day yet hides once it's empty");
  assert.equal(mon.hidden, false);
  assert.equal(soup.select.focused, true, "keyboard: focus stays on the picker after the move");
  assert.equal(area.value, "Mon: Tacos\nWed: Soup, Curry\n\nProduce\n- onion");
  calls[0].resolve(SAVED);
  await flush();
  assert.equal(soup.select.dataset.saved, "2");
  // announced for screen readers (the toast is role="status")
  assert.equal(toast.hidden, false);
  assert.equal(toast.textContent, "Moved Soup to Wednesday.");
});

// Bug risk: on iPhone, focusing a select from a tap can open its picker again, so
// focus only comes back for keyboard users (who'd otherwise lose their place).
test("after a tap, the picker isn't focused again", async () => {
  const { pick, input, soup, groups: [, wed], flush } = weekPage(async () => SAVED);
  await input(false);
  await pick(soup, "2");
  await flush();
  assert.deepEqual(names(wed), ["Soup", "Curry"]);
  assert.equal(soup.select.focused, false);
});

test("everything ticked: nothing to copy, not the plan alone", async () => {
  const { pick, soup, area, flush } = weekPage(async () => SAVED, { unticked: [] });
  await pick(soup, "2");
  await flush();
  assert.equal(area.value, "");
});

test("a meal moved later in the order goes after the earlier ones", async () => {
  const { pick, curry, groups: [mon], flush } = weekPage(async () => SAVED);
  await pick(curry, "0");
  await flush();
  assert.deepEqual(names(mon), ["Tacos", "Curry"]);
});

test("taking every meal off its day drops the plan from the copied list", async () => {
  const { pick, tacos, curry, groups: [mon, , , none], area, toast, flush } = weekPage(async () => SAVED);
  await pick(tacos, "");
  await pick(curry, "");
  await flush();
  assert.equal(mon.hidden, true);
  assert.deepEqual(names(none), ["Soup", "Tacos", "Curry"]);
  assert.equal(area.value, "Produce\n- onion");
  assert.equal(toast.textContent, "Curry has no day now.");
});

test("copied list: items are bulleted and a blank line separates sections", async () => {
  const { pick, tacos, curry, area, flush } = weekPage(async () => SAVED, {
    unticked: ["1 onion", "2 garlic"],
    meat: ["2 lb beef chuck"],
  });
  await pick(tacos, "");
  await pick(curry, "");
  await flush();
  assert.equal(area.value, "Produce\n- 1 onion\n- 2 garlic\n\nMeat & Seafood\n- 2 lb beef chuck");
});

test("a save the server turned down puts the meal back and says so", async () => {
  const { pick, soup, groups: [, wed, , none], area, toast, flush } = weekPage(async () => BROKEN);
  await pick(soup, "2");
  await flush();
  assert.deepEqual(names(none), ["Soup"]);
  assert.equal(none.hidden, false);
  assert.deepEqual(names(wed), ["Curry"]);
  assert.equal(soup.select.value, "", "the picker shows the saved day again");
  assert.equal(area.value, "Mon: Tacos\nWed: Curry\nNo day: Soup\n\nProduce\n- onion");
  assert.match(toast.textContent, /Couldn't save that. Check your Wi-Fi/);
});

// Bug: a save that timed out (or lost its connection) was put back, but the server may
// have saved it anyway, so the page and the database disagreed.
test("a save with no answer stays put and says to refresh", async () => {
  const { pick, soup, groups: [, wed], toast, flush } = weekPage(async () => {
    throw Object.assign(new Error("aborted"), { name: "AbortError" });
  });
  await pick(soup, "2");
  await flush();
  assert.deepEqual(names(wed), ["Soup", "Curry"], "not moved back: it may have saved");
  assert.equal(soup.select.value, "2");
  assert.equal(toast.textContent, "Couldn't tell if that saved. Check your Wi-Fi, then refresh the page.");
});

test("a change the server refuses doesn't blame the Wi-Fi", async () => {
  // e.g. the meal was taken off this week in another tab
  const { pick, soup, toast, flush } = weekPage(async () => GONE);
  await pick(soup, "2");
  await flush();
  assert.equal(soup.select.value, "");
  assert.equal(toast.textContent, "Couldn't set that day. Refresh the page to see this week.");
});

test("a save after the login expired goes to the login page", async () => {
  const { pick, soup, location, flush } = weekPage(async () => LOGGED_OUT);
  await pick(soup, "2");
  await flush();
  assert.equal(location.href, "/login?next=%2Fweek");
  assert.equal(soup.select.value, "");
});

// Bug: quick changes (arrow keys fire a change per step on desktop) sent overlapping
// saves. They could land out of order, and a slow failure rolled back to a stale day.
test("quick changes save one at a time and only the latest pick is sent next", async () => {
  const { fetch, calls } = controlledFetch();
  const { pick, soup, groups: [, , fri], flush } = weekPage(fetch);
  pick(soup, "0");
  await flush(); // the first save is on its way
  pick(soup, "2");
  pick(soup, "4");
  await flush();
  assert.equal(calls.length, 1, "the next save waits for this one");
  calls[0].resolve(SAVED);
  await flush();
  assert.deepEqual(calls.map((c) => c.day), ["0", "4"], "Wed was overtaken before it was sent");
  calls[1].resolve(SAVED);
  await flush();
  assert.equal(soup.select.dataset.saved, "4");
  assert.deepEqual(names(fri), ["Soup"]);
});

test("an older save failing doesn't undo a newer pick", async () => {
  const { fetch, calls } = controlledFetch();
  const { pick, soup, groups: [, , fri, none], toast, flush } = weekPage(fetch);
  pick(soup, "0");
  await flush();
  pick(soup, "4");
  await flush();
  calls[0].reject(new TypeError("Load failed"));
  await flush();
  assert.deepEqual(names(fri), ["Soup"], "still where the user put it");
  assert.equal(soup.select.value, "4");
  assert.equal(toast.hidden, true);
  calls[1].resolve(BROKEN);
  await flush();
  // the newest pick was turned down: back to the last day that was saved
  assert.deepEqual(names(none), ["Soup"]);
  assert.equal(soup.select.value, "");
});

// Bug: rolling back a failed save focused the picker, up to 8s later, wherever the
// user had moved on to.
test("putting a meal back after a failed save doesn't steal focus", async () => {
  const { fetch, calls } = controlledFetch();
  const { pick, soup, flush } = weekPage(fetch);
  pick(soup, "2");
  await flush();
  soup.select.focused = false; // the user moved on
  calls[0].resolve(BROKEN);
  await flush();
  assert.equal(soup.select.value, "");
  assert.equal(soup.select.focused, false);
});

// Bug: one error inside a save broke that meal's queue, so later picks moved the row
// but were never sent.
test("an error inside one save doesn't stop later saves", async () => {
  const { fetch, calls } = controlledFetch();
  const { pick, soup, toast, flush } = weekPage(fetch);
  Object.defineProperty(toast, "textContent", { set() { throw new Error("boom"); }, get() { return ""; } });
  pick(soup, "2");
  await flush();
  calls[0].reject(new TypeError("Load failed")); // saveFailed -> showToast throws
  await flush();
  pick(soup, "4");
  await flush();
  assert.deepEqual(calls.map((c) => c.day), ["2", "4"]);
});

test("picks made together send only the last one", async () => {
  const { fetch, calls } = controlledFetch();
  const { pick, soup, flush } = weekPage(fetch);
  pick(soup, "0");
  pick(soup, "4");
  await flush();
  assert.deepEqual(calls.map((c) => c.day), ["4"]);
});

test("other changes on the page are left alone", async () => {
  const { fetch, calls } = controlledFetch();
  const { document, flush } = weekPage(fetch);
  await document.dispatch("change", new FakeElement({ value: "x" }));
  await flush();
  assert.deepEqual(calls, []);
});
