// Review / Edit recipe: one-line ingredient rows on phones, and undo for Remove
// (design 6.1.2).
import assert from "node:assert/strict";
import { test } from "node:test";
import { FakeElement, fakeMedia, loadApp } from "./harness.mjs";

/** One ingredient row as _ingredient_row.html renders it (server line included). */
function row({ qty = "", unit = "", item = "", note = "", section = "Other", line = "" } = {}) {
  const field = (name, value) => new FakeElement({ value, attrs: { name } });
  const fields = {
    qty: field("qty", qty), unit: field("unit", unit), item: field("item", item),
    note: field("note", note), section: field("section", section),
  };
  const lineEl = new FakeElement({ text: line || (item ? "(server line)" : "No ingredient name") });
  const sectionEl = new FakeElement({ text: section });
  const summary = new FakeElement({ attrs: { "data-row-summary": "", "aria-expanded": "true" } });
  const box = new FakeElement({ attrs: { "data-row-fields": "" } });
  const remove = new FakeElement({ attrs: { "data-remove-row": "" } });
  const li = new FakeElement({
    attrs: { class: "ing-row open", "data-ing-row": "" },
    children: {
      "[data-row-summary]": summary, "[data-row-fields]": box,
      "[data-row-line]": lineEl, "[data-row-section]": sectionEl, "[data-remove-row]": remove,
      ...Object.fromEntries(Object.entries(fields).map(([n, el]) => [`[name="${n}"]`, el])),
    },
    nodes: [summary, box],
  });
  return { li, fields, line: lineEl, section: sectionEl, summary, box, remove };
}

const BEEF = { qty: "2", unit: "lb", item: "beef chuck", note: "cubed", section: "Meat & Seafood" };
const ONION = { qty: "1", item: "onion", section: "Produce" };
const SALT = { item: "salt", section: "Spices" };

function editorPage({ phone = true, rows = [BEEF, ONION, SALT] } = {}) {
  const made = rows.map(row);
  const list = new FakeElement({ attrs: { "data-rows": "" }, nodes: made.map((r) => r.li) });
  const blank = row();
  const template = { content: { firstElementChild: { cloneNode: () => blank.li } } };
  const addButton = new FakeElement({ attrs: { "data-add-row": "" } });
  const form = new FakeElement({
    attrs: { "data-editor": "" },
    children: { "[data-rows]": list, "[data-row-template]": template, "[data-add-row]": addButton },
  });
  addButton.parent = form;
  // rows are whatever is in the list right now (rows get added and removed)
  form.all = {};
  Object.defineProperty(form.all, "[data-ing-row]", { get: () => list.childNodes });
  const undoText = new FakeElement();
  const undoButton = new FakeElement({ attrs: { "data-undo-button": "" } });
  const undo = new FakeElement({ hidden: true, children: { "[data-undo-text]": undoText, "[data-undo-button]": undoButton } });
  const media = fakeMedia(phone);
  const page = loadApp({
    elements: { "[data-editor]": form, "[data-undo]": undo },
    window: { matchMedia: (q) => { assert.equal(q, "(max-width: 39.99rem)"); return media; } },
  });
  const click = (target) => page.document.dispatch("click", target);
  const type = (r, name, value) => { r.fields[name].value = value; return form.dispatch("input", { target: r.fields[name] }); };
  return { ...page, form, list, rows: made, blank, addButton, undo, undoText, undoButton, media, click, type };
}

const isOpen = (r) => r.li.classList.contains("open") && r.summary.getAttribute("aria-expanded") === "true";
const isClosed = (r) => !r.li.classList.contains("open") && r.summary.getAttribute("aria-expanded") === "false";

test("on wide screens every row stays open, as today", () => {
  const page = editorPage({ phone: false });
  assert.equal(page.form.classList.contains("compact"), false);
  assert.ok(page.rows.every(isOpen));
});

test("on phones rows collapse to one line, except one with no ingredient name", () => {
  const page = editorPage({ rows: [BEEF, { qty: "2", section: "Produce" }, SALT] });
  assert.equal(page.form.classList.contains("compact"), true);
  assert.ok(isClosed(page.rows[0]));
  assert.ok(isOpen(page.rows[1]), "a row without a name needs attention");
  assert.ok(isClosed(page.rows[2]));
});

test("each line controls its own fields", () => {
  const page = editorPage();
  const ids = page.rows.map((r) => r.box.id);
  assert.equal(new Set(ids).size, ids.length, "ids are unique");
  for (const r of page.rows) assert.equal(r.summary.getAttribute("aria-controls"), r.box.id);
});

test("tapping a line opens it with focus on the amount; one row open at a time", async () => {
  const page = editorPage();
  const [beef, onion] = page.rows;
  await page.click(beef.summary);
  assert.ok(isOpen(beef));
  assert.equal(beef.fields.qty.focused, true);
  await page.click(onion.summary);
  assert.ok(isOpen(onion));
  assert.ok(isClosed(beef));
  await page.click(onion.summary);
  assert.ok(isClosed(onion), "tapping the open line closes it");
});

test("the line follows the fields, in the recipe page's format", async () => {
  const page = editorPage();
  const [beef] = page.rows;
  await page.type(beef, "qty", "3");
  assert.equal(beef.line.textContent, "3 lb beef chuck, cubed");
  await page.type(beef, "note", "");
  assert.equal(beef.line.textContent, "3 lb beef chuck");
  await page.type(beef, "unit", " ");
  assert.equal(beef.line.textContent, "3 beef chuck");
  await page.type(beef, "section", "Frozen");
  assert.equal(beef.section.textContent, "Frozen");
  await page.type(beef, "item", "");
  assert.equal(beef.line.textContent, "No ingredient name");
  assert.equal(beef.line.classList.contains("empty"), true);
});

test("Add an ingredient opens the new row and closes the others", async () => {
  const page = editorPage();
  await page.click(page.rows[0].summary);
  await page.click(page.addButton);
  const added = page.blank;
  assert.equal(page.list.childNodes.at(-1), added.li);
  assert.ok(isOpen(added));
  assert.ok(isClosed(page.rows[0]));
  assert.equal(added.fields.qty.focused, true);
  assert.ok(added.box.id && added.summary.getAttribute("aria-controls") === added.box.id);
});

test("on wide screens Add an ingredient still focuses the new row's amount", async () => {
  const page = editorPage({ phone: false });
  await page.click(page.addButton);
  assert.equal(page.blank.fields.qty.focused, true);
});

test("Remove takes the row out of the form and Undo puts it back in place", async () => {
  const page = editorPage();
  const [beef, onion, salt] = page.rows;
  await page.click(onion.remove);
  assert.deepEqual(page.list.childNodes, [beef.li, salt.li], "a removed row isn't posted");
  assert.equal(page.undo.hidden, false);
  assert.equal(page.undoText.textContent, "Removed onion.");
  await page.click(page.undoButton);
  assert.deepEqual(page.list.childNodes, [beef.li, onion.li, salt.li]);
  assert.equal(page.undo.hidden, true);
});

test("Undo brings back only the last removed row", async () => {
  const page = editorPage();
  const [beef, onion, salt] = page.rows;
  await page.click(beef.remove);
  await page.click(salt.remove);
  assert.equal(page.undoText.textContent, "Removed salt.");
  await page.click(page.undoButton);
  assert.deepEqual(page.list.childNodes, [onion.li, salt.li]);
});

test("removing an unnamed row says so plainly", async () => {
  const page = editorPage({ rows: [BEEF, { qty: "1" }] });
  await page.click(page.rows[1].remove);
  assert.equal(page.undoText.textContent, "Removed an ingredient.");
});

test("turning a wide window narrow collapses the rows; widening shows them all", () => {
  const page = editorPage({ phone: false });
  page.media.set(true);
  assert.equal(page.form.classList.contains("compact"), true);
  assert.ok(page.rows.every(isClosed));
  page.media.set(false);
  assert.equal(page.form.classList.contains("compact"), false);
});
