// Progressive enhancement. Every page works without this file except Add,
// which needs it to poll the extraction job.
"use strict";

const FETCH_HEADERS = { "X-Requested-With": "fetch" };

// A save that gets no answer within this long has failed. Off the home Wi-Fi (on mobile
// data) the Pi's LAN address never answers, and the request would otherwise hang.
// (Tests read this and the polling limits below with tests/js/harness.mjs appConst.)
const SAVE_TIMEOUT_MS = 8000;

// The Add page checks on its extraction job every POLL_INTERVAL_MS. Dropped Wi-Fi or a
// server error is retried, but not forever: after MAX_POLL_ERRORS in a row, or MAX_POLLS
// checks in all, it gives up and says so.
const POLL_INTERVAL_MS = 1000;
const MAX_POLL_ERRORS = 30;
const MAX_POLLS = 900; // about fifteen minutes; a long video at max effort can take ten

// Photos of a recipe (design 6.2.3): at most MAX_PHOTOS, each shrunk in the browser to
// PHOTO_MAX_SIDE px on its long side (Claude's recommended size, enough to read a
// printed page) and sent as JPEG. The server allows 4 JPEGs of up to 3 MB (app/jobs.py).
const MAX_PHOTOS = 4;
const PHOTO_MAX_SIDE = 1568;
const PHOTO_QUALITY = 0.85;

// The server answers these fetch() posts with 204 once saved. Anything else is a
// failure, including no answer in time, and a 200 that came from being redirected to
// the login page: `error.loggedOut` says when that happened (the login expired).
async function post(form, body = new FormData(form)) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), SAVE_TIMEOUT_MS);
  let resp;
  try {
    resp = await fetch(form.action, { method: "POST", body, headers: FETCH_HEADERS, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
  if (resp.status === 204) return resp;
  const error = new Error(`HTTP ${resp.status}`);
  error.status = resp.status;
  error.loggedOut = resp.redirected && new URL(resp.url).pathname === "/login";
  throw error;
}

function setWeekBadge(delta) {
  const tab = document.querySelector('.tabs a[href="/week"]');
  if (!tab) return;
  let badge = tab.querySelector("[data-week-count]");
  const next = (badge ? parseInt(badge.textContent, 10) : 0) + delta;
  if (next <= 0) { badge?.remove(); return; }
  if (!badge) {
    badge = document.createElement("span");
    badge.className = "badge";
    badge.dataset.weekCount = "";
    tab.append(" ", badge);
  }
  badge.textContent = String(next);
}

// --- Recipes: add/remove from this week without reloading ---------------------
document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (!form.matches("[data-week-toggle]")) return;
  event.preventDefault();
  const button = form.querySelector("button");
  const card = form.closest(".card");
  const adding = button.getAttribute("aria-pressed") !== "true";
  try {
    await post(form);
  } catch {
    form.submit();
    return;
  }
  const name = card.querySelector(".card-name").textContent;
  button.setAttribute("aria-pressed", String(adding));
  button.setAttribute("aria-label", adding ? `Remove ${name} from this week` : `Add ${name} to this week`);
  card.classList.toggle("in-week", adding);
  form.action = form.action.replace(adding ? "/week/add/" : "/week/remove/", adding ? "/week/remove/" : "/week/add/");
  setWeekBadge(adding ? 1 : -1);
});

// --- Recipes: search as you type (design 6.1) ----------------------------------------
// Every card is on the page; typing hides the ones whose name doesn't contain the search
// (any case), like the server does for /?q=. The address keeps the search so refresh and
// Back still work, and a hidden status line tells screen readers how many match.
function initSearch() {
  const input = document.querySelector("[data-search-input]");
  if (!input) return;
  const cards = [...document.querySelectorAll("[data-search-name]")];
  const head = document.querySelector("[data-results-head]");
  const none = document.querySelector("[data-no-match]");
  const noneText = document.querySelector("[data-no-match-text]");
  const status = document.querySelector("[data-search-status]");

  function filter() {
    const q = input.value.trim();
    const needle = q.toLowerCase();
    let shown = 0;
    for (const card of cards) {
      const hit = card.dataset.searchName.toLowerCase().includes(needle);
      card.hidden = !hit;
      if (hit) shown += 1;
    }
    head.textContent = q ? "Results" : "Your recipes";
    head.hidden = shown === 0;
    none.hidden = shown > 0;
    noneText.textContent = `No recipes match “${q}”`;
    status.textContent = !q ? "" : shown === 0 ? "No recipes" : `${shown} ${shown === 1 ? "recipe" : "recipes"}`;
    window.history.replaceState(null, "", q ? `/?q=${encodeURIComponent(q)}` : "/");
  }

  input.addEventListener("input", filter);
  input.form.addEventListener("submit", (event) => {
    event.preventDefault(); // already filtered; no need to reload
    filter();
    input.blur(); // put the keyboard away
  });
}

initSearch();

// --- This week: tick items you already have ------------------------------------
document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (!form.matches("[data-check]")) return;
  event.preventDefault();
  const button = form.querySelector("button");
  const ticking = button.value === "1"; // the button carries the value to send
  const data = new FormData(form);
  data.set("checked", button.value);
  // Show the change straight away, and undo it if the server doesn't save it.
  setTicked(button, ticking);
  try {
    await post(form, data);
  } catch (error) {
    setTicked(button, !ticking);
    saveFailed(error);
  }
});

// The login page, coming back to this page afterwards.
function loginUrl() {
  return `/login?next=${encodeURIComponent(location.pathname + location.search)}`;
}

// After a save that didn't happen: log in again if the login expired, else say so.
function saveFailed(error) {
  if (error.loggedOut) {
    window.location.href = loginUrl();
  } else {
    showToast("Couldn't save that. Check your Wi-Fi and try again.");
  }
}

// --- This week: pick a day for each meal (design 6.1) ----------------------------
// The day saves as soon as it's picked, so the Set buttons (for when this file doesn't
// run) are hidden, and the meal moves under that day's heading straight away.
document.querySelectorAll("[data-day-set]").forEach((button) => { button.hidden = true; });

// Whether the last input was the keyboard rather than a tap or click.
let keyboardInput = false;
document.addEventListener("keydown", () => { keyboardInput = true; }, true);
document.addEventListener("pointerdown", () => { keyboardInput = false; }, true);

document.addEventListener("change", (event) => {
  const select = event.target;
  const form = select.closest?.("[data-day]");
  if (!form) return undefined;
  const meal = form.closest("li");
  const day = select.value;
  const pick = (select._picks = (select._picks ?? 0) + 1);
  // Moving the row drops focus. Put it back for keyboard users, who'd lose their place;
  // not after a tap, as focusing a select on iPhone can open its picker again.
  const refocus = keyboardInput && document.activeElement === select;
  moveMeal(meal, day);
  if (refocus) select.focus();
  // One save at a time per meal, in the order picked, so they can't land out of order
  // (arrow keys on a desktop select fire a change per step). An error in one save
  // mustn't stop the ones after it.
  select._saving = (select._saving ?? Promise.resolve())
    .catch(() => {})
    .then(() => saveDay(form, select, meal, day, pick));
  return select._saving.catch((error) => console.error(error));
});

async function saveDay(form, select, meal, day, pick) {
  const latest = () => pick === select._picks;
  if (!latest()) return; // overtaken by a newer pick before it was sent
  const data = new FormData(form);
  data.set("day", day);
  try {
    await post(form, data);
    select.dataset.saved = day;
    if (!latest()) return;
    const name = meal.querySelector(".meal-name").textContent.trim();
    const heading = document.querySelector(`[data-day-group="${day}"]`).querySelector("h3").textContent.trim();
    showToast(day === "" ? `${name} has no day now.` : `Moved ${name} to ${heading}.`);
  } catch (error) {
    if (!latest()) return; // a newer pick is on its way; it decides where the meal ends up
    if (error.status === undefined) {
      // No answer (timed out or lost the connection): the server may have saved it, so
      // putting the meal back could be wrong too. Leave it and say what to do.
      showToast("Couldn't tell if that saved. Check your Wi-Fi, then refresh the page.");
      return;
    }
    // The server answered without saving: put the meal back on its saved day.
    select.value = select.dataset.saved;
    moveMeal(meal, select.dataset.saved); // no focus: the user may have moved on
    if (error.status >= 400 && error.status < 500) {
      showToast("Couldn't set that day. Refresh the page to see this week."); // e.g. taken off this week elsewhere
    } else {
      saveFailed(error);
    }
  }
}

// Move a meal's row into the group for `day` ("" = no day yet), in its place by the
// order meals were added (data-rank, as the server sorts them), show that group, hide
// the one it left if that's now empty.
function moveMeal(meal, day) {
  const from = meal.closest("[data-day-group]");
  const to = document.querySelector(`[data-day-group="${day}"]`);
  if (!to || to === from) return;
  const list = to.querySelector("ul");
  const rank = Number(meal.dataset.rank);
  const next = [...list.childNodes].find((n) => n.dataset && Number(n.dataset.rank) > rank);
  list.insertBefore(meal, next ?? null);
  to.hidden = false;
  from.hidden = !from.querySelector("ul").lastElementChild;
}

function setTicked(button, ticked) {
  button.setAttribute("aria-checked", String(ticked));
  button.value = ticked ? "" : "1";
}

// --- The copied list's text (design 6.6) ----------------------------------------------
// Built from the page when Copy or Share is tapped, so it always matches what's shown,
// whatever was ticked or moved since the page loaded. This is the only place the format
// lives: the server doesn't build it (Copy and Share need this script anyway).
function listText() {
  // one block per section: its name, then "- item" lines; a blank line between sections
  const sections = [];
  document.querySelectorAll(".aisle").forEach((aisle) => {
    const items = [...aisle.querySelectorAll('.check[aria-checked="false"] .line')].map((l) => `- ${l.textContent.trim()}`);
    if (items.length) sections.push([aisle.querySelector("h3").textContent.trim(), ...items].join("\n"));
  });
  // the plan only comes with a list: with everything ticked there's nothing to copy
  if (!sections.length) return "";
  return [planText(), ...sections].filter(Boolean).join("\n\n");
}

// The week's plan above the list: one line per day with meals, in page order ("Mon:
// Tacos, Curry"), then "No day: …". Empty until at least one meal has a day.
function planText() {
  const out = [];
  let anyDay = false;
  document.querySelectorAll("[data-day-group]").forEach((group) => {
    const names = [...group.querySelectorAll(".meal-name")].map((n) => n.textContent.trim());
    if (!names.length) return;
    if (group.dataset.dayGroup !== "") anyDay = true;
    out.push(`${group.dataset.short}: ${names.join(", ")}`);
  });
  return anyDay ? out.join("\n") : "";
}

// --- Confirm destructive actions --------------------------------------------------
document.addEventListener("submit", (event) => {
  const message = event.target.dataset?.confirm;
  if (message && !window.confirm(message)) event.preventDefault();
}, true);

// --- Copy list ---------------------------------------------------------------------
async function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return true;
  }
  // Plain-HTTP fallback (LAN without Tailscale): select a textarea and copy.
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.style.cssText = "position:fixed;top:0;left:0;opacity:0;font-size:16px";
  document.body.append(area);
  area.focus();
  area.setSelectionRange(0, text.length);
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { ok = false; }
  area.remove();
  return ok;
}

function showToast(message) {
  const toast = document.querySelector("[data-toast]");
  toast.textContent = message;
  toast.hidden = false;
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => { toast.hidden = true; }, 4000);
}

// Copy the list (design 6.6); `okMessage` is what to say when it worked.
async function copyList(okMessage = "Copied. Paste it into Notes.") {
  const text = listText();
  if (!text) { showToast("Nothing to copy. Everything is ticked."); return; }
  let ok = false;
  try { ok = await copyText(text); } catch { ok = false; }
  if (ok) { showToast(okMessage); return; }
  // Last resort: show the text, selected, with a Select all button (design 6.6), so it
  // can be copied by hand. The button selects it again after a stray tap loses it.
  const area = document.querySelector("[data-notes-text]");
  area.value = text;
  area.classList.remove("visually-hidden");
  area.removeAttribute("aria-hidden");
  area.removeAttribute("tabindex");
  // short and scrollable: it sits in the sticky bar, and Select all doesn't need it all on show
  area.rows = Math.min(6, text.split("\n").length + 1);
  const selectAll = document.querySelector("[data-select-all]");
  if (selectAll) selectAll.hidden = false;
  selectNotesText();
  showToast("Couldn't copy automatically. Tap Select all, then Copy.");
}

// Select all of the list text in the box. iPhone Safari ignores select() on its own,
// so the range is set too.
function selectNotesText() {
  const area = document.querySelector("[data-notes-text]");
  area.focus();
  area.select();
  area.setSelectionRange(0, area.value.length);
}

// Share the list through the share sheet (design 6.6). Same text as Copy, no title.
async function shareList() {
  const text = listText();
  if (!text) { showToast("Nothing to share. Everything is ticked."); return; }
  try {
    await navigator.share({ text });
  } catch (err) {
    if (err?.name === "AbortError") return; // closed the sheet: nothing to say
    await copyList("Couldn't open sharing, so the list was copied instead.");
  }
}

// Web Share only exists on https:// (a "secure context"): there, Share leads and
// Copy steps back to a quiet button. Elsewhere the bar is Copy list alone.
function initShare() {
  const share = document.querySelector("[data-share]");
  if (!share || typeof navigator.share !== "function") return;
  share.hidden = false;
  document.querySelector("[data-copy]").classList.replace("primary", "quiet");
}

initShare();

document.addEventListener("click", (event) => {
  if (event.target.closest("[data-share]")) shareList();
  else if (event.target.closest("[data-copy]")) copyList();
  else if (event.target.closest("[data-select-all]")) selectNotesText();
});

// --- Editor: ingredient rows (design 6.1.2) -------------------------------------------
// On phones ("compact") each row shows one readable line and opens to edit, one at a
// time. Everywhere, Add an ingredient opens a new row and Remove can be undone.
// Without this script every row shows all its fields, which is the wide layout.
function initEditor() {
  const form = document.querySelector("[data-editor]");
  if (!form) return;
  const undo = document.querySelector("[data-undo]");
  const phone = window.matchMedia("(max-width: 39.99rem)");
  let rowCount = 0;
  let removed = null; // { row, parent, next } of the last removed row, for Undo

  const field = (row, name) => row.querySelector(`[name="${name}"]`);
  const rows = () => [...form.querySelectorAll("[data-ing-row]")];
  const compact = () => form.classList.contains("compact");

  function setOpen(row, open) {
    row.classList.toggle("open", open);
    row.querySelector("[data-row-summary]").setAttribute("aria-expanded", String(open));
  }

  function openOnly(row) {
    for (const other of rows()) if (other !== row) setOpen(other, false);
    setOpen(row, true);
    field(row, "qty").focus();
  }

  // Same format as the ingredient_line filter: "2 lb beef chuck, cubed".
  function updateLine(row) {
    const value = (name) => field(row, name).value.trim();
    const line = row.querySelector("[data-row-line]");
    const text = [value("qty"), value("unit"), value("item")].filter(Boolean).join(" ");
    line.textContent = value("item") ? (value("note") ? `${text}, ${value("note")}` : text) : "No ingredient name";
    line.classList.toggle("empty", !value("item"));
    row.querySelector("[data-row-section]").textContent = value("section");
  }

  function setUp(row) {
    rowCount += 1;
    const fields = row.querySelector("[data-row-fields]");
    fields.id = `ing-fields-${rowCount}`;
    row.querySelector("[data-row-summary]").setAttribute("aria-controls", fields.id);
  }

  // Phones: rows with a name close; a row without one needs attention, so stays open.
  function layout() {
    form.classList.toggle("compact", phone.matches);
    for (const row of rows()) setOpen(row, !phone.matches || !field(row, "item").value.trim());
  }

  rows().forEach(setUp);
  layout();
  phone.addEventListener("change", layout);

  function showUndo(row) {
    const name = field(row, "item").value.trim();
    undo.querySelector("[data-undo-text]").textContent = name ? `Removed ${name}.` : "Removed an ingredient.";
    undo.hidden = false;
    clearTimeout(undo._timer);
    undo._timer = setTimeout(() => { undo.hidden = true; removed = null; }, 5000);
  }

  form.addEventListener("input", (event) => {
    const row = event.target.closest("[data-ing-row]");
    if (row) updateLine(row);
  });

  document.addEventListener("click", (event) => {
    const summary = event.target.closest("[data-row-summary]");
    if (summary) {
      const row = summary.closest("[data-ing-row]");
      if (row.classList.contains("open")) setOpen(row, false);
      else openOnly(row);
      return;
    }
    if (event.target.closest("[data-add-row]")) {
      const row = form.querySelector("[data-row-template]").content.firstElementChild.cloneNode(true);
      form.querySelector("[data-rows]").append(row);
      setUp(row);
      if (compact()) openOnly(row);
      else field(row, "qty").focus();
      return;
    }
    const remove = event.target.closest("[data-remove-row]");
    if (remove) {
      const row = remove.closest("[data-ing-row]");
      // Detached rows aren't posted. Undo keeps only the latest one.
      removed = { row, parent: row.parentElement, next: row.nextSibling };
      row.remove();
      showUndo(row);
      return;
    }
    if (event.target.closest("[data-undo-button]") && removed) {
      removed.parent.insertBefore(removed.row, removed.next);
      removed = null;
      undo.hidden = true;
    }
  });
}

initEditor();

// --- Add: photos of a recipe (design 6.2.3) ----------------------------------------------
// A phone photo is 3-5 MB, often HEIC. Drawn to a canvas and saved as JPEG it is a few
// hundred KB that the Pi and Claude can read. An <img> applies the photo's EXIF
// rotation (Safari 13.1+), so the canvas copy is the right way up. Rejects if the
// browser can't read the file.
async function shrinkPhoto(file, maxSide = PHOTO_MAX_SIDE) {
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const scale = Math.min(1, maxSide / Math.max(img.naturalWidth, img.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
    canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", PHOTO_QUALITY));
    // Let go of the canvas's pixels now: iOS Safari caps the total canvas memory.
    canvas.width = 0;
    canvas.height = 0;
    if (!blob) throw new Error("the photo couldn't be saved as JPEG");
    return blob;
  } finally {
    URL.revokeObjectURL(url);
  }
}

function photoCountText(count) {
  if (!count) return "";
  const photos = count === 1 ? "1 photo" : `${count} photos`;
  return `${photos} chosen. Anything typed above is sent with them as a note.`;
}

// The file picker, its count line, its error line and Remove photos. Returns the chosen
// files, live, so start() can send them; with no picker on the page there are never
// any. `onChange` runs when photos are chosen or removed (the link label uses it).
function initPhotoPicker(form, onChange = () => {}) {
  const input = form.querySelector("[data-photos]");
  if (!input) return () => [];
  const count = document.querySelector("[data-photo-count]");
  const error = document.querySelector("[data-photo-error]");
  const clear = form.querySelector("[data-photos-clear]");
  const box = form.querySelector("textarea[name=source]");
  let chosen = [];

  function show() {
    count.textContent = photoCountText(chosen.length);
    clear.hidden = chosen.length === 0;
    box.required = chosen.length === 0; // with photos, the text is an optional note
    // The link label reads this: the text is a note, never fetched (#161 review).
    if (chosen.length) box.dataset.note = "";
    else delete box.dataset.note;
    onChange();
  }

  input.addEventListener("change", () => {
    const files = [...(input.files || [])];
    error.hidden = true;
    if (files.length > MAX_PHOTOS) {
      chosen = [];
      input.value = "";
      error.textContent = `Choose at most ${MAX_PHOTOS} photos.`;
      error.hidden = false;
    } else {
      chosen = files;
    }
    show();
  });
  clear.addEventListener("click", () => {
    chosen = [];
    input.value = "";
    show();
    input.focus(); // the button just hid itself; the picker is the natural next stop
  });
  return () => chosen;
}

// What Get recipe sends: the form's text, and the chosen photos shrunk. The file
// input's own entry is dropped (without photos the browser would send an empty file).
// One photo at a time: four full-size camera photos decoded at once (up to ~200 MB
// each) can run iOS Safari out of memory.
async function jobBody(form, photos) {
  const body = new FormData(form);
  body.delete("photos");
  for (const [i, file] of photos.entries()) {
    body.append("photos", await shrinkPhoto(file), `photo-${i + 1}.jpg`);
  }
  return body;
}

// --- Add: start a job and poll it ------------------------------------------------------
function initAdd() {
  const form = document.querySelector("[data-add-form]");
  if (!form) return;
  const progress = document.querySelector("[data-progress]");
  const steps = document.querySelector("[data-progress-steps]");
  const hint = document.querySelector("[data-progress-hint]");
  const error = document.querySelector("[data-error]");
  const button = form.querySelector("button[type=submit]"); // not Paste, which comes first
  const updateKind = initSourceHelpers(form);
  const chosenPhotos = initPhotoPicker(form, updateKind);

  // The steps grow as the server reports stages (design 6.1): which ones happen depends
  // on the post (e.g. the video is only listened to if the caption has no recipe), so
  // only steps that have started are shown. "Starting…" is replaced by the first stage.
  function setStep(li, state) {
    li.dataset.state = state;
    if (state !== "current") li.textContent = li.dataset.stage.replace(/…$/, "");
  }

  function showStage(stage) {
    const last = steps.lastElementChild;
    if (last && last.dataset.stage === stage) return;
    if (last?.dataset.placeholder !== undefined) last.remove();
    else if (last) setStep(last, "done");
    const li = document.createElement("li");
    li.dataset.stage = stage;
    li.textContent = stage;
    setStep(li, "current");
    steps.append(li);
  }

  function fail(message) {
    const last = steps.lastElementChild;
    if (last) setStep(last, "failed");
    hint.hidden = true;
    error.textContent = message;
    error.hidden = false;
    button.disabled = false;
    button.textContent = "Try again";
  }

  // polling limits: POLL_INTERVAL_MS, MAX_POLL_ERRORS, MAX_POLLS (top of this file)
  const TOO_LONG = "This is taking too long. Try again, or paste the recipe text instead.";

  async function poll(id) {
    let errors = 0;
    for (let polls = 1; ; polls += 1) {
      await new Promise((r) => setTimeout(r, POLL_INTERVAL_MS));
      let job;
      try {
        const resp = await fetch(`/api/jobs/${id}`, { headers: FETCH_HEADERS });
        if (resp.status === 401) { window.location = loginUrl(); return; }
        if (resp.status === 404) { fail("The app lost track of this recipe. Try again."); return; }
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        job = await resp.json();
        errors = 0;
      } catch {
        errors += 1; // flaky Wi-Fi or a server hiccup: keep trying for a while
        if (errors >= MAX_POLL_ERRORS) { fail("Couldn't check on the recipe. Check your Wi-Fi and try again."); return; }
        if (polls >= MAX_POLLS) { fail(TOO_LONG); return; }
        continue;
      }
      if (job.stage) showStage(job.stage);
      if (job.status === "done") {
        if (steps.lastElementChild) setStep(steps.lastElementChild, "done");
        window.location = `/review/${id}`;
        return;
      }
      if (job.status === "failed") { fail(job.error); return; }
      if (polls >= MAX_POLLS) { fail(TOO_LONG); return; }
    }
  }

  async function start() {
    error.hidden = true;
    progress.hidden = false;
    hint.hidden = false;
    for (const li of [...steps.childNodes]) li.remove();
    showStage("Starting…");
    steps.lastElementChild.dataset.placeholder = "";
    button.disabled = true;
    let body;
    try {
      body = await jobBody(form, chosenPhotos());
    } catch {
      fail("Couldn't read one of the photos. Try a different photo.");
      return;
    }
    let resp;
    try {
      resp = await fetch("/api/jobs", { method: "POST", body, headers: FETCH_HEADERS });
    } catch {
      fail("Couldn't reach the app. Check your Wi-Fi and try again.");
      return;
    }
    if (resp.status === 401) { window.location = loginUrl(); return; }
    // An error page from the server (or a proxy) may not be JSON: that's the app's
    // problem, not the Wi-Fi's.
    const job = await resp.json().catch(() => null);
    if (!resp.ok || !job) { fail(job?.detail || "The app had a problem starting this. Try again."); return; }
    poll(job.id);
  }

  form.addEventListener("submit", (event) => { event.preventDefault(); start(); });
  if (form.hasAttribute("data-autostart")) start();
}

// --- Add: Paste button and "what is this" label (design 6.2.1) ---------------------------
// The label follows the server's rules in app/extraction/platforms.py: one http(s)
// link with no spaces is a link (to a known platform or a web page); one short line of
// share text around one platform link is that link (shared_link, design 6.2.2);
// anything else is recipe text. The platform domains and the share-text limit come
// from the page, rendered from that module.
function linkKind(text, linkKinds) {
  let url = null;
  try { url = new URL(text); } catch { return null; }
  if (!["http:", "https:"].includes(url.protocol) || !url.hostname) return null;
  const host = url.hostname.toLowerCase();
  const kind = linkKinds.find((k) => k.domains.some((d) => host === d || host.endsWith(`.${d}`)));
  return kind ? kind.label : "Web page";
}

function sourceKind(text, linkKinds, shareTextMax) {
  const trimmed = text.trim();
  if (!trimmed) return "";
  if (!trimmed.includes(" ")) {
    const kind = linkKind(trimmed, linkKinds);
    if (kind) return kind;
  }
  const links = trimmed.includes("\n") ? [] : (trimmed.match(/https?:\/\/\S+/gi) || []);
  if (links.length === 1) {
    const link = links[0].replace(/[.,)!]+$/, "");
    const rest = trimmed.replace(links[0], " ").trim();
    const kind = rest.length <= shareTextMax ? linkKind(link, linkKinds) : null;
    if (kind && kind !== "Web page") return `${kind} (link found in the text)`;
  }
  return "Recipe text";
}

function initSourceHelpers(form) {
  const box = form.querySelector("textarea[name=source]");
  const label = form.querySelector("[data-source-kind]");
  const paste = form.querySelector("[data-paste]");
  let linkKinds = [];
  try { linkKinds = JSON.parse(label.dataset.linkKinds); } catch { linkKinds = []; }
  const shareTextMax = Number(label.dataset.shareTextMax) || 0;

  function update() {
    // With photos chosen the text is sent as a note with them (design 6.2.3).
    const note = box.dataset.note !== undefined;
    const kind = note ? (box.value.trim() ? "Note sent with the photos" : "") : sourceKind(box.value, linkKinds, shareTextMax);
    // Only touch the live region when the kind changes, so typing isn't re-announced.
    if (label.textContent !== kind) label.textContent = kind;
  }
  box.addEventListener("input", update);
  update();

  // Reading the clipboard needs a secure context (HTTPS); otherwise long-press to paste.
  if (!navigator.clipboard?.readText) return update;
  paste.hidden = false;
  paste.addEventListener("click", async () => {
    let text = "";
    try { text = await navigator.clipboard.readText(); } catch { return; } // refused: nothing changes
    if (!text.trim()) return;
    box.value = text.trim();
    update();
  });
  return update;
}

initAdd();

// --- Recipe: ½×/1×/2× scaling and Cook Mode ---------------------------------------------
// The server renders each amount at all three scales (data-half / data-double);
// scaling just swaps the text, so fractions match the grocery list's formatting.
function initCookTools() {
  const tools = document.querySelector("[data-cook-tools]");
  if (!tools) return;
  tools.hidden = false;

  tools.querySelector("[data-scale]").addEventListener("click", (event) => {
    const button = event.target.closest("[data-factor]");
    if (!button) return;
    const factor = button.dataset.factor;
    for (const b of tools.querySelectorAll("[data-factor]")) {
      b.setAttribute("aria-pressed", String(b === button));
    }
    for (const el of document.querySelectorAll("[data-scaled]")) {
      if (el.dataset.single === undefined) el.dataset.single = el.textContent;
      el.textContent = el.dataset[factor];
    }
  });

  initCookMode(tools);
}

// Cook Mode (design 6.1.1): bigger ingredients and steps, tap to cross them off
// (display only, like scaling), steps opened, and the screen kept awake where the
// browser allows it (Screen Wake Lock needs https://).
function initCookMode(tools) {
  const toggle = tools.querySelector("[data-cook-mode]");
  const hint = tools.querySelector("[data-cook-mode-hint]");
  const area = document.querySelector("[data-cook-area]");
  const steps = area.querySelector("[data-steps]");
  const canWake = "wakeLock" in navigator;
  hint.hidden = canWake; // its text explains that http:// can't keep the screen awake
  let lock = null;
  let asking = false; // a lock request is in flight
  let crosses = []; // the cross-off buttons while Cook Mode is on
  const on = () => toggle.getAttribute("aria-checked") === "true";

  async function acquire() {
    if (!canWake || lock || asking) return; // one lock, one request at a time
    asking = true;
    try {
      const got = await navigator.wakeLock.request("screen");
      // Cook Mode may have been turned off while we waited: let the screen sleep.
      if (!on()) { await got.release(); return; }
      lock = got;
      // iOS drops the lock when the page is hidden; it's taken again on return.
      got.addEventListener("release", () => { if (lock === got) lock = null; });
    } catch {
      lock = null;
      hint.textContent = "Couldn't keep your screen awake, so it may still lock.";
      hint.hidden = false;
    } finally {
      asking = false;
    }
  }

  // Each ingredient row and step gets a real button around its contents, so it
  // works by keyboard and screen reader; the amounts move with it and still scale.
  function addCrossButtons() {
    for (const list of area.querySelectorAll("[data-cross-list]")) {
      for (const item of list.querySelectorAll("li")) {
        const button = document.createElement("button");
        button.type = "button";
        button.classList.add("cross");
        button.setAttribute("data-cross", list.dataset.crossList);
        button.setAttribute("aria-pressed", "false");
        button.append(...item.childNodes);
        item.append(button);
        crosses.push(button);
      }
    }
  }

  function removeCrossButtons() {
    for (const button of crosses) {
      button.parentElement.append(...button.childNodes);
      button.remove();
    }
    crosses = [];
  }

  // The first step not crossed off is where the cook is.
  function markCurrentStep() {
    let found = false;
    for (const button of crosses) {
      if (button.getAttribute("data-cross") !== "steps") continue;
      if (!found && button.getAttribute("aria-pressed") === "false") {
        button.setAttribute("aria-current", "step");
        found = true;
      } else {
        button.removeAttribute("aria-current");
      }
    }
  }

  area.addEventListener("click", (event) => {
    const button = event.target.closest("[data-cross]");
    if (!button) return;
    button.setAttribute("aria-pressed", String(button.getAttribute("aria-pressed") !== "true"));
    markCurrentStep();
  });

  toggle.addEventListener("click", async () => {
    const turningOn = !on();
    toggle.setAttribute("aria-checked", String(turningOn));
    area.classList.toggle("cooking", turningOn);
    if (turningOn) {
      if (steps) steps.open = true;
      addCrossButtons();
      markCurrentStep();
      await acquire();
    } else {
      removeCrossButtons(); // and with them the cross-offs: the next cook starts fresh
      hint.hidden = canWake;
      await lock?.release();
      lock = null;
    }
  });

  // Coming back to the tab: take the lock again if Cook Mode is still on.
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && on() && !lock) acquire();
  });
}

initCookTools();
