// Saving ticks on This week, and the add-to-week button on Recipes.
// Bug: a tick that failed to save (flaky Wi-Fi, server error) did nothing and said
// nothing, and one sent after the login expired looked saved: fetch followed the
// redirect to the login page and counted its 200 as success. The server answers
// these fetch() posts with 204, so nothing else counts as saved.
import assert from "node:assert/strict";
import { test } from "node:test";
import { FakeElement, appConst, loadApp } from "./harness.mjs";

const SAVED = { ok: true, status: 204, redirected: false, url: "http://meals/week/check" };
const LOGGED_OUT = { ok: true, status: 200, redirected: true, url: "http://meals/login?next=%2Fweek%2Fcheck" };
const SAVE_TIMEOUT_MS = appConst("SAVE_TIMEOUT_MS"); // how long a save waits for the Pi

/** A fetch whose answer the test controls; `sent` records each request body. */
function controlledFetch() {
  const calls = [];
  const fetch = (url, opts) => new Promise((resolve, reject) => {
    calls.push({ url, body: opts.body, resolve, reject });
    // like the browser: aborting the request rejects it with an AbortError
    opts.signal?.addEventListener("abort", () => reject(Object.assign(new Error("aborted"), { name: "AbortError" })));
  });
  return { fetch, calls };
}

/** One grocery line's tick form, as week.html renders it (unticked). */
function weekPage(fetch) {
  const button = new FakeElement({ value: "1", attrs: { role: "checkbox", "aria-checked": "false" } });
  const form = new FakeElement({
    selectors: ["[data-check]"],
    children: { button },
  });
  form.action = "/week/check?next=/week";
  const toast = new FakeElement({ hidden: true });
  const area = new FakeElement({ value: "Produce\nonion" });
  const location = { pathname: "/week", search: "", href: "" };
  const page = loadApp({
    elements: { "[data-toast]": toast, "[data-notes-text]": area },
    fetch,
    location,
  });
  const tick = () => page.document.dispatch("submit", form);
  return { ...page, form, button, toast, location, tick };
}

test("a tick shows straight away and sends checked=1", async () => {
  const { fetch, calls } = controlledFetch();
  const { tick, button, toast, flush } = weekPage(fetch);
  const ev = await Promise.race([tick(), flush().then(() => null)]);
  assert.equal(ev, null, "handler is still waiting for the server");
  assert.equal(button.getAttribute("aria-checked"), "true");
  assert.equal(calls.length, 1);
  assert.equal(calls[0].body.data.get("checked"), "1");
  calls[0].resolve(SAVED);
  await flush();
  assert.equal(button.getAttribute("aria-checked"), "true");
  assert.equal(button.value, "");
  assert.equal(toast.hidden, true);
});

for (const [name, outcome] of [
  ["the network fails", (call) => call.reject(new TypeError("Load failed"))],
  ["the server errors", (call) => call.resolve({ ok: false, status: 500, redirected: false, url: "" })],
]) {
  test(`when ${name}, the tick is undone and a message says so`, async () => {
    const { fetch, calls } = controlledFetch();
    const { tick, button, toast, flush } = weekPage(fetch);
    tick();
    await flush();
    outcome(calls[0]);
    await flush();
    await flush();
    assert.equal(button.getAttribute("aria-checked"), "false");
    assert.equal(button.value, "1");
    assert.equal(toast.hidden, false);
    assert.equal(toast.textContent, "Couldn't save that. Check your Wi-Fi and try again.");
  });
}

// Bug: with Wi-Fi off the iPhone uses mobile data, where the Pi's LAN address never
// answers; the request just hung, so the tick stayed on with no message.
test("when the Pi doesn't answer in time, the tick is undone and a message says so", async () => {
  const { fetch } = controlledFetch(); // never answers
  const { tick, button, toast, flush, timers, fireTimers } = weekPage(fetch);
  tick();
  await flush();
  assert.equal(button.getAttribute("aria-checked"), "true", "shown straight away");
  assert.ok(timers.some((t) => t.ms === SAVE_TIMEOUT_MS && !t.cleared), "a time limit is set");
  fireTimers(SAVE_TIMEOUT_MS);
  await flush();
  await flush();
  assert.equal(button.getAttribute("aria-checked"), "false");
  assert.equal(toast.textContent, "Couldn't save that. Check your Wi-Fi and try again.");
});

test("a save that's answered in time cancels its time limit", async () => {
  const { fetch, calls } = controlledFetch();
  const { tick, button, flush, timers } = weekPage(fetch);
  tick();
  await flush();
  calls[0].resolve(SAVED);
  await flush();
  const limits = timers.filter((t) => t.ms === SAVE_TIMEOUT_MS);
  assert.equal(limits.length, 1);
  assert.equal(limits[0].cleared, true);
  assert.equal(button.getAttribute("aria-checked"), "true");
});

test("when the login has expired, the tick is undone and the login page opens", async () => {
  const { fetch, calls } = controlledFetch();
  const { tick, button, location, flush } = weekPage(fetch);
  tick();
  await flush();
  calls[0].resolve(LOGGED_OUT);
  await flush();
  await flush();
  assert.equal(button.getAttribute("aria-checked"), "false");
  assert.equal(location.href, "/login?next=%2Fweek");
});

// Recipes: the + on a card. post() used to accept the login page's 200 as success.
function homeCard(fetch) {
  const button = new FakeElement({ attrs: { "aria-pressed": "false" } });
  const name = new FakeElement({ text: "Birria Tacos" });
  const form = new FakeElement({ selectors: ["[data-week-toggle]"], children: { button } });
  form.action = "/week/add/1?next=/";
  const card = new FakeElement({ selectors: [".card"], children: { ".card-name": name, form } });
  form.parent = card;
  const page = loadApp({ elements: {}, fetch });
  return { ...page, form, button, card, toggle: () => page.document.dispatch("submit", form) };
}

test("add to week: a 204 updates the card without reloading", async () => {
  const { toggle, form, button, card, flush } = homeCard(async () => SAVED);
  await toggle();
  await flush();
  assert.equal(button.getAttribute("aria-pressed"), "true");
  assert.equal(card.classList.contains("in-week"), true);
  assert.equal(form.submitted, undefined);
});

test("add to week after the login expired falls back to a normal form post", async () => {
  const { toggle, form, button, flush } = homeCard(async () => LOGGED_OUT);
  await toggle();
  await flush();
  assert.equal(form.submitted, true, "the browser posts the form and lands on the login page");
  assert.equal(button.getAttribute("aria-pressed"), "false");
});
