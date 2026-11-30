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

/** The Add page's form, laid out like add.html: Paste is the form's first button. */
function addPage({ navigator = {}, source = "" } = {}) {
  const box = new FakeElement({ value: source });
  const label = new FakeElement();
  label.dataset.linkKinds = JSON.stringify(KINDS);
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
  const elements = {
    "[data-add-form]": form,
    "[data-progress]": new FakeElement({ hidden: true }),
    "[data-stage]": new FakeElement(),
    "[data-error]": new FakeElement({ hidden: true }),
  };
  const page = loadApp({ elements, navigator });
  return { ...page, form, box, label, paste, submit };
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
  ["Check out this video! https://www.tiktok.com/t/abc", "Recipe text"],
  ["2 cups rice\n1 onion", "Recipe text"],
  ["ftp://x.com", "Recipe text"],
  ["tiktok.com/x", "Recipe text"],
  ["https://", "Recipe text"],
  ["mailto:a@b.c", "Recipe text"],
];

for (const [text, expected] of CASES) {
  test(`sourceKind(${JSON.stringify(text)}) is ${JSON.stringify(expected)}`, () => {
    const { app } = loadApp();
    assert.equal(app.sourceKind(text, KINDS), expected);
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
