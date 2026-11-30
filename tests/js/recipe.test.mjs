// Recipe page: ½×/1×/2× scaling and Cook Mode (design 6.1.1).
import assert from "node:assert/strict";
import { test } from "node:test";
import { FakeElement, loadApp } from "./harness.mjs";

const HTTP_HINT = "Your screen may still lock: keeping it awake needs the app's https:// address.";

function amount(single, half, double) {
  const el = new FakeElement({ text: single, attrs: { class: "ing-amt", "data-scaled": "" } });
  el.dataset.half = half;
  el.dataset.double = double;
  return el;
}

function crossList(kind, rows) {
  const list = new FakeElement({ attrs: { "data-cross-list": kind }, all: { li: rows }, nodes: rows });
  list.dataset.crossList = kind;
  return list;
}

/** A fake Wake Lock that records requests and can be released by the browser.
 *  slow: requests wait until the test calls grant(), like a real request in flight. */
function fakeWakeLock({ fails = false, slow = false } = {}) {
  const wl = { requests: 0, locks: [], waiting: [] };
  wl.grant = () => wl.waiting.shift()();
  wl.request = async (type) => {
    assert.equal(type, "screen");
    wl.requests += 1;
    if (fails) throw new Error("NotAllowedError");
    if (slow) await new Promise((resolve) => wl.waiting.push(resolve));
    const lock = {
      released: false,
      onRelease: [],
      addEventListener(type, fn) { if (type === "release") this.onRelease.push(fn); },
      async release() { this.released = true; this.onRelease.forEach((fn) => fn()); },
    };
    wl.locks.push(lock);
    return lock;
  };
  return wl;
}

/** The recipe page as recipe.html renders it: ingredients, optional steps, cook tools. */
function recipePage({ wakeLock, steps = ["Sear the beef", "Add the onion", "Braise for 3 hours"] } = {}) {
  const amounts = [amount("2 lb", "1 lb", "4 lb"), amount("1", "½", "2")];
  const ingredients = ["beef chuck", "onion"].map(
    (name, i) => new FakeElement({ nodes: [new FakeElement({ text: name, attrs: { class: "ing-name" } }), amounts[i]] }),
  );
  const ingList = crossList("ingredients", ingredients);
  const stepRows = steps.map((text) => new FakeElement({ nodes: [new FakeElement({ text })] }));
  const stepList = crossList("steps", stepRows);
  const details = steps.length ? new FakeElement({ attrs: { "data-steps": "" }, nodes: [stepList] }) : null;
  const area = new FakeElement({
    attrs: { class: "recipe", "data-cook-area": "" },
    children: details ? { "[data-steps]": details } : {},
    all: { "[data-cross-list]": details ? [ingList, stepList] : [ingList] },
    nodes: details ? [ingList, details] : [ingList],
  });

  const factors = ["half", "single", "double"].map((factor) => {
    const b = new FakeElement({ attrs: { "aria-pressed": String(factor === "single"), "data-factor": factor } });
    b.dataset.factor = factor;
    return b;
  });
  const scale = new FakeElement();
  const toggle = new FakeElement({ attrs: { role: "switch", "aria-checked": "false" } });
  const hint = new FakeElement({ hidden: true, text: HTTP_HINT });
  const tools = new FakeElement({
    hidden: true,
    children: { "[data-scale]": scale, "[data-cook-mode]": toggle, "[data-cook-mode-hint]": hint },
    all: { "[data-factor]": factors },
  });

  const page = loadApp({
    elements: { "[data-cook-tools]": tools, "[data-cook-area]": area },
    all: { "[data-scaled]": amounts },
    navigator: wakeLock ? { wakeLock } : {},
  });
  const crossButtons = (rows) => rows.map((li) => li.childNodes.find((n) => n.hasAttribute?.("data-cross")));
  return {
    ...page, area, details, tools, toggle, hint, scale, factors, amounts, ingredients, stepRows,
    ingButtons: () => crossButtons(ingredients),
    stepButtons: () => crossButtons(stepRows),
    switchCookMode: async () => { await toggle.dispatch("click"); await page.flush(); },
    tap: (button) => area.dispatch("click", { target: button }),
    scaleTo: (factor) => scale.dispatch("click", { target: factors.find((b) => b.dataset.factor === factor) }),
  };
}

const pressed = (b) => b.getAttribute("aria-pressed");

test("the cook tools appear when JS runs; over https:// there's no screen-lock hint", () => {
  const { tools, hint } = recipePage({ wakeLock: fakeWakeLock() });
  assert.equal(tools.hidden, false);
  assert.equal(hint.hidden, true);
});

test("on plain http:// Cook Mode still works, with a hint that the screen may lock", async () => {
  const page = recipePage();
  assert.equal(page.hint.hidden, false);
  assert.equal(page.hint.textContent, HTTP_HINT);
  await page.switchCookMode();
  assert.equal(page.toggle.getAttribute("aria-checked"), "true");
  assert.equal(page.area.classList.contains("cooking"), true);
  assert.ok(page.ingButtons().every(Boolean));
});

test("turning Cook Mode on: bigger text, steps open, items become buttons, screen kept awake", async () => {
  const wakeLock = fakeWakeLock();
  const page = recipePage({ wakeLock });
  await page.switchCookMode();
  assert.equal(page.area.classList.contains("cooking"), true);
  assert.equal(page.details.open, true);
  assert.equal(wakeLock.requests, 1);
  for (const button of [...page.ingButtons(), ...page.stepButtons()]) {
    assert.ok(button, "every ingredient and step is wrapped in a button");
    assert.equal(button.type, "button");
    assert.equal(pressed(button), "false");
  }
  // the original content moved into the button, so the amount can still be scaled
  const [beef] = page.ingButtons();
  assert.equal(beef.childNodes[1], page.amounts[0]);
});

test("tapping an ingredient crosses it off, and tapping again brings it back", async () => {
  const page = recipePage({ wakeLock: fakeWakeLock() });
  await page.switchCookMode();
  const [beef, onion] = page.ingButtons();
  await page.tap(beef);
  assert.equal(pressed(beef), "true");
  assert.equal(pressed(onion), "false");
  await page.tap(beef);
  assert.equal(pressed(beef), "false");
});

test("the first step not crossed off is the current one", async () => {
  const page = recipePage({ wakeLock: fakeWakeLock() });
  await page.switchCookMode();
  const [sear, onion, braise] = page.stepButtons();
  assert.equal(sear.getAttribute("aria-current"), "step");
  assert.equal(onion.getAttribute("aria-current"), null);
  await page.tap(sear);
  assert.equal(sear.getAttribute("aria-current"), null);
  assert.equal(onion.getAttribute("aria-current"), "step");
  await page.tap(onion);
  await page.tap(braise);
  assert.ok(page.stepButtons().every((b) => b.getAttribute("aria-current") === null), "all done: no current step");
  await page.tap(sear);
  assert.equal(sear.getAttribute("aria-current"), "step");
});

test("crossing off ingredients doesn't change the current step", async () => {
  const page = recipePage({ wakeLock: fakeWakeLock() });
  await page.switchCookMode();
  await page.tap(page.ingButtons()[0]);
  assert.equal(page.stepButtons()[0].getAttribute("aria-current"), "step");
});

test("turning Cook Mode off restores the page, clears cross-offs and releases the screen", async () => {
  const wakeLock = fakeWakeLock();
  const page = recipePage({ wakeLock });
  await page.switchCookMode();
  await page.tap(page.ingButtons()[0]);
  await page.tap(page.stepButtons()[0]);
  await page.switchCookMode();
  assert.equal(page.toggle.getAttribute("aria-checked"), "false");
  assert.equal(page.area.classList.contains("cooking"), false);
  assert.equal(wakeLock.locks[0].released, true);
  assert.ok(page.ingButtons().every((b) => b === undefined), "no buttons left");
  assert.equal(page.ingredients[0].childNodes[1], page.amounts[0], "content is back in the row");
  await page.switchCookMode();
  assert.ok([...page.ingButtons(), ...page.stepButtons()].every((b) => pressed(b) === "false"), "a fresh start");
});

test("scaling works in Cook Mode and keeps cross-offs", async () => {
  const page = recipePage({ wakeLock: fakeWakeLock() });
  await page.switchCookMode();
  const [beef] = page.ingButtons();
  await page.tap(beef);
  await page.scaleTo("double");
  assert.equal(page.amounts[0].textContent, "4 lb");
  assert.equal(page.ingButtons()[0], beef);
  assert.equal(pressed(beef), "true");
  await page.scaleTo("single");
  assert.equal(page.amounts[0].textContent, "2 lb");
});

test("a recipe without steps still has Cook Mode for its ingredients", async () => {
  const page = recipePage({ wakeLock: fakeWakeLock(), steps: [] });
  await page.switchCookMode();
  assert.equal(page.area.classList.contains("cooking"), true);
  assert.ok(page.ingButtons().every(Boolean));
});

test("if the screen can't be kept awake, Cook Mode stays on and says so", async () => {
  const page = recipePage({ wakeLock: fakeWakeLock({ fails: true }) });
  await page.switchCookMode();
  assert.equal(page.toggle.getAttribute("aria-checked"), "true");
  assert.equal(page.area.classList.contains("cooking"), true);
  assert.equal(page.hint.hidden, false);
  assert.equal(page.hint.textContent, "Couldn't keep your screen awake, so it may still lock.");
  await page.switchCookMode();
  assert.equal(page.hint.hidden, true, "the message goes when Cook Mode is turned off");
});

test("coming back to the tab takes the screen lock again", async () => {
  const wakeLock = fakeWakeLock();
  const page = recipePage({ wakeLock });
  await page.switchCookMode();
  await wakeLock.locks[0].release(); // iOS releases the lock when the page is hidden
  await page.document.dispatch("visibilitychange", null);
  await page.flush();
  assert.equal(wakeLock.requests, 2);
});

// Bug: turning Cook Mode off while the screen lock was still being requested left the
// screen kept awake: the lock arrived after Off had run, and nothing released it.
test("turning Cook Mode off before the screen lock arrives still lets the screen sleep", async () => {
  const wakeLock = fakeWakeLock({ slow: true });
  const page = recipePage({ wakeLock });
  page.toggle.dispatch("click"); // On: the request is still in flight
  await page.flush();
  await page.switchCookMode(); // Off
  wakeLock.grant();
  await page.flush();
  assert.equal(wakeLock.locks.length, 1);
  assert.equal(wakeLock.locks[0].released, true, "the late lock is released straight away");
});

test("only one screen lock is asked for at a time", async () => {
  const wakeLock = fakeWakeLock({ slow: true });
  const page = recipePage({ wakeLock });
  page.toggle.dispatch("click");
  await page.flush();
  await page.document.dispatch("visibilitychange", null); // tab shown while still asking
  await page.flush();
  assert.equal(wakeLock.requests, 1);
  wakeLock.grant();
  await page.flush();
  await page.document.dispatch("visibilitychange", null); // already held: not asked again
  assert.equal(wakeLock.requests, 1);
  assert.equal(wakeLock.locks[0].released, false, "kept while Cook Mode is on");
});
