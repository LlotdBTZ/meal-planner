// Add page: the "what is this" label and the Paste button (design 6.2.1).
import assert from "node:assert/strict";
import { test } from "node:test";
import { FakeElement, appConst, loadApp } from "./harness.mjs";

// What the server renders into data-link-kinds (app/routes/pages.py LINK_LABELS +
// app/extraction/platforms.py). test_pages.py checks the server side of this.
const KINDS = [
  { label: "TikTok video", domains: ["tiktok.com"] },
  { label: "Instagram post", domains: ["instagram.com"] },
  { label: "YouTube video", domains: ["youtube.com", "youtu.be"] },
];
const SHARE_TEXT_MAX = 200; // platforms.MAX_SHARE_TEXT, rendered as data-share-text-max

/** The Add page's form, laid out like add.html: Paste is the form's first button. */
function addPage({ navigator = {}, source = "", fetch, extra = {}, extraElements = {} } = {}) {
  const box = new FakeElement({ value: source });
  const label = new FakeElement();
  label.dataset.linkKinds = JSON.stringify(KINDS);
  label.dataset.shareTextMax = String(SHARE_TEXT_MAX);
  const paste = new FakeElement({ hidden: true });
  const submit = new FakeElement({ attrs: { type: "submit" }, text: "Get recipe" });
  const form = new FakeElement({
    selectors: ["[data-add-form]"],
    children: {
      "textarea[name=source]": box,
      "[data-source-kind]": label,
      "[data-paste]": paste,
      button: paste,
      "button[type=submit]": submit,
      ...extra,
    },
  });
  const progress = new FakeElement({ hidden: true });
  const stepsList = new FakeElement();
  const hint = new FakeElement();
  const error = new FakeElement({ hidden: true });
  const elements = {
    "[data-add-form]": form,
    "[data-progress]": progress,
    "[data-progress-steps]": stepsList,
    "[data-progress-hint]": hint,
    "[data-error]": error,
    ...extraElements,
  };
  const page = loadApp({ elements, navigator, fetch });
  return { ...page, form, box, label, paste, submit, progress, stepsList, hint, error };
}

// Mirrors app/extraction/platforms.py: is_url() then detect_platform().
const CASES = [
  ["", ""],
  ["   ", ""],
  ["https://www.tiktok.com/@chef/video/1", "TikTok video"],
  ["https://vm.tiktok.com/ZM/", "TikTok video"],
  ["HTTPS://WWW.TIKTOK.COM/x", "TikTok video"],
  ["https://www.instagram.com/reel/C/", "Instagram post"],
  ["https://youtu.be/abc", "YouTube video"],
  ["https://m.youtube.com/shorts/x", "YouTube video"],
  ["https://www.seriouseats.com/birria", "Web page"],
  ["https://nottiktok.com/x", "Web page"],
  ["  https://x.com/a  ", "Web page"],
  // share text around one social link (design 6.2.2), same cases as test_shared_link
  ["Check out this video! https://www.tiktok.com/t/abc", "TikTok video (link found in the text)"],
  ["Check out @chef's video! #birria https://vm.tiktok.com/ZMabc/", "TikTok video (link found in the text)"],
  ["https://www.instagram.com/reel/Cabc/?igsh=x1 so good", "Instagram post (link found in the text)"],
  ["Watch this: https://youtu.be/abc.", "YouTube video (link found in the text)"],
  ["(https://www.tiktok.com/@a/video/1)!", "TikTok video (link found in the text)"],
  ["x".repeat(199) + " https://youtu.be/abc", "YouTube video (link found in the text)"],
  ["x".repeat(201) + " https://youtu.be/abc", "Recipe text"],
  ["1 lb shrimp\n2 cloves garlic\nhttps://www.tiktok.com/@chef/video/1", "Recipe text"],
  ["Two: https://youtu.be/a https://youtu.be/b", "Recipe text"],
  ["Birria! https://www.seriouseats.com/birria", "Recipe text"],
  ["see ftp://tiktok.com/x", "Recipe text"],
  ["2 cups rice\n1 onion", "Recipe text"],
  ["ftp://x.com", "Recipe text"],
  ["tiktok.com/x", "Recipe text"],
  ["https://", "Recipe text"],
  ["mailto:a@b.c", "Recipe text"],
];

for (const [text, expected] of CASES) {
  test(`sourceKind(${JSON.stringify(text)}) is ${JSON.stringify(expected)}`, () => {
    const { app } = loadApp();
    assert.equal(app.sourceKind(text, KINDS, SHARE_TEXT_MAX), expected);
  });
}

test("the label follows what's typed", async () => {
  const { box, label } = addPage();
  assert.equal(label.textContent, "");
  box.value = "https://www.instagram.com/reel/C/";
  await box.dispatch("input");
  assert.equal(label.textContent, "Instagram post");
});

test("the label is set from a prefilled box (?url=)", () => {
  const { label } = addPage({ source: "https://youtu.be/abc" });
  assert.equal(label.textContent, "YouTube video");
});

test("Paste stays hidden without clipboard read access (plain http://)", () => {
  const { paste } = addPage({ navigator: {} });
  assert.equal(paste.hidden, true);
});

test("Paste fills the box and updates the label, without submitting", async () => {
  const clipboard = { readText: async () => "  https://www.tiktok.com/@a/video/1\n" };
  const { paste, box, label, submit, flush } = addPage({ navigator: { clipboard } });
  assert.equal(paste.hidden, false);
  await paste.dispatch("click");
  await flush();
  assert.equal(box.value, "https://www.tiktok.com/@a/video/1");
  assert.equal(label.textContent, "TikTok video");
  assert.equal(submit.disabled, false);
});

test("Paste leaves the box alone when the clipboard is empty or refused", async () => {
  for (const readText of [async () => "   ", async () => { throw new Error("NotAllowedError"); }]) {
    const { paste, box, label, flush } = addPage({ navigator: { clipboard: { readText } }, source: "2 cups rice" });
    await paste.dispatch("click");
    await flush();
    assert.equal(box.value, "2 cups rice");
    assert.equal(label.textContent, "Recipe text");
  }
});


// Regression (v0.8.0): initAdd took the form's first <button>, which became Paste
// once Paste was added before Get recipe, so Paste got disabled and relabelled.
function jobApi(ok, body) {
  return async () => ({ ok, status: ok ? 200 : 400, json: async () => body });
}
const clipboard = { readText: async () => "" };

test("while a recipe is being fetched, Get recipe is disabled, not Paste", async () => {
  const page = addPage({ navigator: { clipboard }, source: "https://youtu.be/abc", fetch: jobApi(true, { id: 7 }) });
  await page.form.dispatch("submit");
  await page.flush();
  assert.equal(page.submit.disabled, true);
  assert.equal(page.paste.disabled, false);
});

test("after a failure, Get recipe says Try again and Paste is untouched", async () => {
  const page = addPage({ navigator: { clipboard }, source: "https://youtu.be/abc", fetch: jobApi(false, { detail: "That link didn't work." }) });
  await page.form.dispatch("submit");
  await page.flush();
  assert.equal(page.submit.disabled, false);
  assert.equal(page.submit.textContent, "Try again");
  assert.equal(page.paste.textContent, "");
  assert.equal(page.paste.disabled, false);
  assert.equal(page.document.querySelector("[data-error]").textContent, "That link didn't work.");
});

// Progress steps while a recipe is fetched (design 6.1): a list that grows as the
// server reports stages; finished steps are ticked, the current one is marked.
function jobServer(statuses) {
  // POST /api/jobs starts job 7; each GET /api/jobs/7 answers with the next status
  const queue = [...statuses];
  return async (url, opts = {}) => {
    if (opts.method === "POST") return { ok: true, status: 200, json: async () => ({ id: 7 }) };
    assert.equal(url, "/api/jobs/7");
    const body = queue.length > 1 ? queue.shift() : queue[0];
    return { ok: true, status: 200, json: async () => body };
  };
}

const steps = (page) => page.stepsList.childNodes.map((li) => [li.textContent, li.dataset.state]);

async function startJob(page) {
  await page.form.dispatch("submit");
  await page.flush();
}
const POLL_INTERVAL_MS = appConst("POLL_INTERVAL_MS");

async function nextPoll(page) {
  page.fireTimers(POLL_INTERVAL_MS); // the poller waits this long between checks
  await page.flush();
  await page.flush();
}

test("each stage the server reports becomes a step; finished steps are ticked", async () => {
  const page = addPage({
    source: "https://www.tiktok.com/@a/video/1",
    fetch: jobServer([
      { status: "running", stage: "Fetching the post…" },
      { status: "running", stage: "Fetching the post…" },
      { status: "running", stage: "Reading the caption…" },
      { status: "running", stage: "Listening to the video…" },
    ]),
  });
  await startJob(page);
  assert.equal(page.progress.hidden, false);
  assert.deepEqual(steps(page), [["Starting…", "current"]]);
  await nextPoll(page);
  assert.deepEqual(steps(page), [["Fetching the post…", "current"]], "Starting… is replaced, not ticked");
  await nextPoll(page);
  assert.deepEqual(steps(page), [["Fetching the post…", "current"]], "the same stage isn't repeated");
  await nextPoll(page);
  await nextPoll(page);
  assert.deepEqual(steps(page), [
    ["Fetching the post", "done"],
    ["Reading the caption", "done"],
    ["Listening to the video…", "current"],
  ]);
});

test("when the recipe is ready the last step is ticked and the review opens", async () => {
  const page = addPage({
    source: "2 cups rice",
    fetch: jobServer([{ status: "running", stage: "Reading your text…" }, { status: "done" }]),
  });
  await startJob(page);
  await nextPoll(page);
  await nextPoll(page);
  assert.deepEqual(steps(page), [["Reading your text", "done"]]);
  assert.equal(page.app.window.location, "/review/7");
});

test("a failure marks the step it stopped at, keeps the steps, and shows why", async () => {
  const page = addPage({
    source: "https://www.tiktok.com/@a/video/1",
    fetch: jobServer([
      { status: "running", stage: "Fetching the post…" },
      { status: "failed", stage: "Fetching the post…", error: "That post is private." },
    ]),
  });
  await startJob(page);
  await nextPoll(page);
  await nextPoll(page);
  assert.deepEqual(steps(page), [["Fetching the post", "failed"]]);
  assert.equal(page.progress.hidden, false, "you can see how far it got");
  assert.equal(page.hint.hidden, true, "no 'can take a minute' once it's over");
  assert.equal(page.error.hidden, false);
  assert.equal(page.error.textContent, "That post is private.");
  assert.equal(page.submit.textContent, "Try again");
});

test("trying again starts a fresh list", async () => {
  const page = addPage({
    source: "https://www.tiktok.com/@a/video/1",
    fetch: jobServer([{ status: "failed", stage: "Fetching the post…", error: "Nope." }]),
  });
  await startJob(page);
  await nextPoll(page);
  await startJob(page);
  assert.deepEqual(steps(page), [["Starting…", "current"]]);
  assert.equal(page.hint.hidden, false);
  assert.equal(page.error.hidden, true);
});

// Bug: the poller only stopped on done, failed or 401, so a lost job (404) or a
// broken server (5xx with an HTML body) kept the page on "Starting…" forever.
// The limits come from app.js itself: errors in a row it puts up with, and the most
// checks (about fifteen minutes at one a second) before it gives up.
const MAX_POLL_ERRORS = appConst("MAX_POLL_ERRORS");
const MAX_POLLS = appConst("MAX_POLLS");

function brokenServer(answers) {
  // POST starts job 7; each GET answers with the next response (the last one repeats)
  const queue = [...answers];
  let polls = 0;
  const server = async (url, opts = {}) => {
    if (opts.method === "POST") return { ok: true, status: 200, json: async () => ({ id: 7 }) };
    polls += 1;
    const answer = queue.length > 1 ? queue.shift() : queue[0];
    if (answer === "offline") throw new TypeError("Failed to fetch");
    if (typeof answer === "number") {
      return { ok: false, status: answer, json: async () => { throw new SyntaxError("not JSON"); } };
    }
    return { ok: true, status: 200, json: async () => answer };
  };
  server.polls = () => polls;
  return server;
}

test("a job the server has lost stops polling and says so", async () => {
  const fetch = brokenServer([404]);
  const page = addPage({ source: "2 cups rice", fetch });
  await startJob(page);
  await nextPoll(page);
  assert.equal(page.error.hidden, false);
  assert.match(page.error.textContent, /lost track/);
  assert.equal(page.submit.disabled, false);
  await nextPoll(page);
  assert.equal(fetch.polls(), 1, "no more polling");
});

test("server errors are retried for a while, then reported", async () => {
  const fetch = brokenServer([500]);
  const page = addPage({ source: "2 cups rice", fetch });
  await startJob(page);
  for (let i = 0; i < MAX_POLL_ERRORS - 1; i += 1) await nextPoll(page);
  assert.equal(page.error.hidden, true, "a few errors in a row are tolerated");
  await nextPoll(page);
  assert.equal(page.error.hidden, false);
  assert.match(page.error.textContent, /Couldn't check on the recipe/);
  assert.equal(page.submit.textContent, "Try again");
  await nextPoll(page);
  assert.equal(fetch.polls(), MAX_POLL_ERRORS, "no more polling");
});

test("dropped Wi-Fi is retried, and the count starts over once it's back", async () => {
  const offline = Array(MAX_POLL_ERRORS - 1).fill("offline");
  const fetch = brokenServer([...offline, { status: "running", stage: "Reading your text…" },
    ...offline, { status: "done" }]);
  const page = addPage({ source: "2 cups rice", fetch });
  await startJob(page);
  for (let i = 0; i < 2 * offline.length + 2; i += 1) await nextPoll(page);
  assert.equal(page.error.hidden, true);
  assert.equal(page.app.window.location, "/review/7");
});

test("a job that never finishes is given up on", async () => {
  const fetch = brokenServer([{ status: "running", stage: "Listening to the video…" }]);
  const page = addPage({ source: "https://www.tiktok.com/@a/video/1", fetch });
  await startJob(page);
  for (let i = 0; i < MAX_POLLS - 1; i += 1) await nextPoll(page);
  assert.equal(page.error.hidden, true);
  await nextPoll(page);
  assert.equal(page.error.hidden, false);
  assert.match(page.error.textContent, /taking too long/);
  assert.deepEqual(steps(page), [["Listening to the video", "failed"]]);
});

// Bug: Get recipe showed "Not logged in" with a Try again that kept failing, and a
// server error page (not JSON) was blamed on the Wi-Fi.
test("Get recipe with an expired login goes to log in, then back to Add", async () => {
  const fetch = async () => ({ ok: false, status: 401, json: async () => ({ detail: "Not logged in" }) });
  const page = addPage({ source: "https://youtu.be/abc", fetch });
  page.app.location.pathname = "/add";
  page.app.location.search = "?url=https%3A%2F%2Fyoutu.be%2Fabc";
  await page.form.dispatch("submit");
  await page.flush();
  assert.equal(page.app.window.location, "/login?next=%2Fadd%3Furl%3Dhttps%253A%252F%252Fyoutu.be%252Fabc");
  assert.equal(page.error.hidden, true, "no error message on the way to log in");
});

test("a server error page when starting is reported as the app's problem, not the Wi-Fi", async () => {
  const fetch = async () => ({ ok: false, status: 500, json: async () => { throw new SyntaxError("not JSON"); } });
  const page = addPage({ source: "2 cups rice", fetch });
  await page.form.dispatch("submit");
  await page.flush();
  assert.equal(page.error.hidden, false);
  assert.equal(page.error.textContent, "The app had a problem starting this. Try again.");
  assert.equal(page.submit.textContent, "Try again");
});

test("no connection at all when starting is still blamed on the Wi-Fi", async () => {
  const fetch = async () => { throw new TypeError("Failed to fetch"); };
  const page = addPage({ source: "2 cups rice", fetch });
  await page.form.dispatch("submit");
  await page.flush();
  assert.equal(page.error.textContent, "Couldn't reach the app. Check your Wi-Fi and try again.");
});

// --- Photos of a recipe (design 6.2.3) ---------------------------------------------------
/** The Add page with its photo picker; the form's own fields come from `formData`. */
function photoPage({ fetch } = {}) {
  const input = new FakeElement({ attrs: { type: "file" } });
  const clear = new FakeElement({ hidden: true });
  const count = new FakeElement();
  const photoError = new FakeElement({ hidden: true });
  const page = addPage({
    fetch,
    extra: { "[data-photos]": input, "[data-photos-clear]": clear },
    extraElements: { "[data-photo-count]": count, "[data-photo-error]": photoError },
  });
  // Without photos chosen, a browser's FormData still has an empty file for the input.
  page.form.formData = [["source", "serves 6"], ["photos", "empty file"]];
  return { ...page, input, clear, count, photoError };
}

async function choose(page, files) {
  page.input.files = files;
  await page.input.dispatch("change");
}

test("choosing photos says how many, makes the text a note, and offers Remove", async () => {
  const page = photoPage();
  await choose(page, ["a"]);
  assert.equal(page.count.textContent, "1 photo chosen. Anything typed above is sent with them as a note.");
  await choose(page, ["a", "b"]);
  assert.match(page.count.textContent, /^2 photos chosen\./);
  assert.equal(page.clear.hidden, false);
  assert.equal(page.box.required, false);
});

test("more than four photos are refused, by the picker, and none are kept", async () => {
  // Code review of #161: the error shows next to the picker (design 6.2.3), not in
  // the page's error line under Get recipe.
  const page = photoPage();
  await choose(page, ["a", "b", "c", "d", "e"]);
  assert.equal(page.photoError.textContent, "Choose at most 4 photos.");
  assert.equal(page.photoError.hidden, false);
  assert.equal(page.error.hidden, true);
  assert.equal(page.count.textContent, "");
  assert.equal(page.input.value, "");
  assert.equal(page.box.required, true);
  await choose(page, ["a"]); // a good choice clears the error
  assert.equal(page.photoError.hidden, true);
});

test("Remove photos clears them and puts focus back on the picker", async () => {
  const page = photoPage();
  await choose(page, ["a", "b"]);
  await page.clear.dispatch("click");
  assert.equal(page.count.textContent, "");
  assert.equal(page.clear.hidden, true);
  assert.equal(page.box.required, true);
  assert.equal(page.input.value, "");
  assert.equal(page.input.focused, true);
});

test("Get recipe sends the photos shrunk, in order, with the note", async () => {
  const sent = [];
  const page = photoPage({ fetch: async (url, opts) => { sent.push(opts.body); return { ok: false, status: 400, json: async () => ({ detail: "x" }) }; } });
  page.app.shrinkPhoto = async (file) => `small ${file}`;
  await choose(page, ["a", "b"]);
  await page.form.dispatch("submit");
  await page.flush();
  assert.equal(sent.length, 1);
  assert.equal(sent[0].getAll("source")[0], "serves 6");
  assert.deepEqual(JSON.parse(JSON.stringify(sent[0].getAll("photos"))), [
    { blob: "small a", filename: "photo-1.jpg" },
    { blob: "small b", filename: "photo-2.jpg" },
  ]);
});

test("without photos, the picker's empty file isn't sent", async () => {
  const sent = [];
  const page = photoPage({ fetch: async (url, opts) => { sent.push(opts.body); return { ok: false, status: 400, json: async () => ({}) }; } });
  await page.form.dispatch("submit");
  await page.flush();
  assert.deepEqual(sent[0].getAll("photos"), []);
});

test("a photo the browser can't read stops before anything is sent", async () => {
  let fetched = false;
  const page = photoPage({ fetch: async () => { fetched = true; } });
  page.app.shrinkPhoto = async () => { throw new Error("can't decode"); };
  await choose(page, ["a"]);
  await page.form.dispatch("submit");
  await page.flush();
  assert.equal(fetched, false);
  assert.equal(page.error.textContent, "Couldn't read one of the photos. Try a different photo.");
  assert.equal(page.submit.textContent, "Try again");
});

/** Image, URL and canvas stand-ins for shrinkPhoto. */
function shrinkFakes({ width, height, blob = "jpeg", decodes = true }) {
  const log = { revoked: [], drawn: null, toBlob: null };
  class Image { decode() { return decodes ? Promise.resolve() : Promise.reject(new Error("bad")); } get naturalWidth() { return width; } get naturalHeight() { return height; } }
  const URL = { createObjectURL: () => "blob:1", revokeObjectURL: (u) => log.revoked.push(u) };
  const canvas = {
    width: 0,
    height: 0,
    getContext: () => ({ drawImage: (img, x, y, w, h) => { log.drawn = [w, h]; } }),
    toBlob: (cb, type, quality) => { log.toBlob = [type, quality]; cb(blob); },
  };
  return { globals: { Image, URL }, createElement: () => canvas, log, canvas };
}

test("shrinkPhoto fits the long side to 1568 px and saves a JPEG", async () => {
  const fakes = shrinkFakes({ width: 3024, height: 4032 });
  const { app } = loadApp(fakes);
  assert.equal(await app.shrinkPhoto("file"), "jpeg");
  assert.deepEqual(fakes.log.drawn, [1176, appConst("PHOTO_MAX_SIDE")]);
  assert.deepEqual(fakes.log.toBlob, ["image/jpeg", appConst("PHOTO_QUALITY")]);
  assert.deepEqual(fakes.log.revoked, ["blob:1"]);
  // The canvas's pixels are let go at once (#161 review), not when it's collected.
  assert.deepEqual([fakes.canvas.width, fakes.canvas.height], [0, 0]);
});

test("shrinkPhoto never enlarges a small photo", async () => {
  const fakes = shrinkFakes({ width: 800, height: 600 });
  await loadApp(fakes).app.shrinkPhoto("file");
  assert.deepEqual(fakes.log.drawn, [800, 600]);
});

test("shrinkPhoto rejects a photo it can't read or save, and still lets go of it", async () => {
  for (const fakes of [shrinkFakes({ width: 1, height: 1, decodes: false }), shrinkFakes({ width: 1, height: 1, blob: null })]) {
    await assert.rejects(loadApp(fakes).app.shrinkPhoto("file"));
    assert.deepEqual(fakes.log.revoked, ["blob:1"]);
  }
});

test("with photos chosen, the label calls the text a note, not a link", async () => {
  // Code review of #161: a link typed next to photos is never fetched, so the label
  // mustn't say "TikTok video".
  const page = photoPage();
  page.box.value = "https://www.tiktok.com/@chef/video/1";
  await page.box.dispatch("input");
  assert.equal(page.label.textContent, "TikTok video");
  await choose(page, ["a"]);
  assert.equal(page.label.textContent, "Note sent with the photos");
  page.box.value = "";
  await page.box.dispatch("input");
  assert.equal(page.label.textContent, "");
  page.box.value = "https://www.tiktok.com/@chef/video/1";
  await page.clear.dispatch("click");
  assert.equal(page.label.textContent, "TikTok video");
});

test("photos are shrunk one at a time, so a phone never holds several full-size", async () => {
  // Code review of #161: four 48 MP photos decoded at once can run Safari out of memory.
  const sent = [];
  const page = photoPage({ fetch: async (url, opts) => { sent.push(opts.body); return { ok: false, status: 400, json: async () => ({}) }; } });
  let busy = 0;
  let most = 0;
  page.app.shrinkPhoto = async (file) => {
    busy += 1;
    most = Math.max(most, busy);
    await new Promise((r) => setImmediate(r));
    busy -= 1;
    return `small ${file}`;
  };
  await choose(page, ["a", "b", "c"]);
  await page.form.dispatch("submit");
  for (let i = 0; i < 5; i += 1) await page.flush();
  assert.equal(most, 1);
  assert.deepEqual(sent[0].getAll("photos").map((p) => p.blob), ["small a", "small b", "small c"]);
});
