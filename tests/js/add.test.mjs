// Add page: the "what is this" label and the Paste button (design 6.2.1).
import assert from "node:assert/strict";
import { test } from "node:test";
import { FakeElement, loadApp } from "./harness.mjs";

// What the server renders into data-link-kinds (app/routes/pages.py LINK_LABELS +
// app/extraction/platforms.py). test_pages.py checks the server side of this.
const KINDS = [
  { label: "TikTok video", domains: ["tiktok.com"] },
  { label: "Instagram post", domains: ["instagram.com"] },
  { label: "YouTube video", domains: ["youtube.com", "youtu.be"] },
];
const SHARE_TEXT_MAX = 200; // platforms.MAX_SHARE_TEXT, rendered as data-share-text-max

/** The Add page's form, laid out like add.html: Paste is the form's first button. */
function addPage({ navigator = {}, source = "", fetch } = {}) {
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
async function nextPoll(page) {
  page.fireTimers(1000); // the poller waits a second between checks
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
