// Loads app/static/app.js into a sandbox with a small fake DOM, so its functions
// and event listeners can be tested with Node's built-in test runner. No browser,
// no npm packages. app.js is a classic script: its top-level function declarations
// become properties of the sandbox, e.g. `app.sourceKind(...)`.
import { readFileSync } from "node:fs";
import vm from "node:vm";

const APP_JS = readFileSync(new URL("../../app/static/app.js", import.meta.url), "utf8");

/** A stand-in for a DOM element: just the parts app.js uses. */
export class FakeElement {
  constructor({
    tag = "", selectors = [], attrs = {}, value = "", text = "", hidden = false, children = {}, all = {}, nodes = [],
  } = {}) {
    this.tag = tag; // e.g. "li", so matches("li") and closest("li") work
    this.selectors = selectors; // extra selectors matches() answers true for ([attr] and .class work anyway)
    this.attrs = { ...attrs };
    this.value = value;
    this.textContent = text;
    this.hidden = hidden;
    this.disabled = false;
    this.dataset = {};
    this.children = children; // selector -> FakeElement, for querySelector
    this.parent = null;
    for (const child of Object.values(children)) child.parent = this;
    this.all = all; // selector -> [FakeElement], for querySelectorAll
    this.listeners = {};
    this.focused = false;
    this.selected = false;
    this.style = {};
    this.open = false; // <details>
    const classes = new Set((attrs.class || "").split(/\s+/).filter(Boolean));
    this.classList = {
      add: (c) => classes.add(c),
      remove: (c) => classes.delete(c),
      contains: (c) => classes.has(c),
      toggle: (c, on = !classes.has(c)) => (on ? classes.add(c) : classes.delete(c), on),
      replace: (a, b) => classes.delete(a) && (classes.add(b), true),
      toString: () => [...classes].join(" "),
    };
    this.childNodes = []; // a real child list: append() moves nodes, remove() detaches
    this.append(...nodes);
  }
  getAttribute(name) { return name in this.attrs ? this.attrs[name] : null; }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  removeAttribute(name) { delete this.attrs[name]; }
  hasAttribute(name) { return name in this.attrs; }
  matches(selector) {
    if (this.selectors.includes(selector) || (this.tag && selector === this.tag)) return true;
    const attr = /^\[([\w-]+)\]$/.exec(selector);
    if (attr) return this.hasAttribute(attr[1]);
    return selector.startsWith(".") && this.classList.contains(selector.slice(1));
  }
  closest(selector) { return this.matches(selector) ? this : (this.parent?.closest(selector) ?? null); }
  querySelector(selector) { return this.children[selector] ?? null; }
  querySelectorAll(selector) {
    return this.all[selector] ?? (this.children[selector] ? [this.children[selector]] : []);
  }
  get parentElement() { return this.parent; }
  get lastElementChild() { return this.childNodes.at(-1) ?? null; }
  get nextSibling() {
    const siblings = this.parent?.childNodes ?? [];
    return siblings[siblings.indexOf(this) + 1] ?? null;
  }
  insertBefore(node, ref) {
    if (node.parent) node.parent.childNodes = node.parent.childNodes.filter((n) => n !== node);
    node.parent = this;
    const at = ref ? this.childNodes.indexOf(ref) : -1;
    if (at < 0) this.childNodes.push(node);
    else this.childNodes.splice(at, 0, node);
    return node;
  }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  focus() { this.focused = true; }
  blur() { this.blurred = true; }
  select() { this.selected = true; }
  setSelectionRange() { this.selected = true; }
  remove() {
    this.removed = true;
    if (this.parent) this.parent.childNodes = this.parent.childNodes.filter((n) => n !== this);
    this.parent = null;
  }
  submit() { this.submitted = true; }
  append(...nodes) {
    for (const node of nodes) {
      if (typeof node !== "object") continue; // plain text such as the badge's " " spacer
      if (node.parent) node.parent.childNodes = node.parent.childNodes.filter((n) => n !== node);
      node.parent = this;
      this.childNodes.push(node);
    }
  }
  /** Run this element's own listeners for `type`; resolves to the event when they finish. */
  dispatch(type, event = {}) {
    const ev = { target: this, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...event };
    return Promise.all((this.listeners[type] || []).map((fn) => fn(ev))).then(() => ev);
  }
}

/**
 * A top-level `const` from app.js, e.g. appConst("MAX_POLLS"), so tests use the real
 * value instead of a copy. They aren't sandbox properties like functions are, but later
 * code run in the same context can see them.
 */
export function appConst(name) {
  if (!/^[A-Z][A-Z0-9_]*$/.test(name)) throw new Error(`not a constant name: ${name}`);
  return vm.runInContext(name, loadApp().app);
}

/** A MediaQueryList stand-in; call `.set(true)` to change it and notify listeners. */
export function fakeMedia(matches) {
  const listeners = [];
  return {
    matches,
    addEventListener: (type, fn) => type === "change" && listeners.push(fn),
    set(value) { this.matches = value; listeners.forEach((fn) => fn({ matches: value })); },
  };
}

/**
 * Run app.js against a fake page.
 *   elements: selector -> FakeElement, answered by document.querySelector
 *   navigator, fetch, window: overrides for those globals
 *   execCommand: document.execCommand (the plain-http copy fallback); fails by default
 *   location: the page's location (window.location is the same object)
 *   globals: Image and URL stand-ins (for shrinking photos); createElement: document's
 * Returns { app, document, flush }: `app` holds app.js's functions; `document.dispatch`
 * runs document-level listeners (app.js delegates most events to document).
 */
export function loadApp({
  elements = {}, all = {}, navigator = {}, fetch, window = {}, execCommand = () => false,
  location = { pathname: "/", search: "", href: "" }, globals = {}, createElement,
} = {}) {
  const docListeners = {};
  const document = {
    querySelector: (s) => elements[s] ?? null,
    querySelectorAll: (s) => all[s] ?? (elements[s] ? [elements[s]] : []),
    addEventListener: (type, fn) => (docListeners[type] ||= []).push(fn),
    createElement: createElement ?? (() => new FakeElement()),
    body: new FakeElement(),
    visibilityState: "visible",
    execCommand,
    /** Dispatch `type` at document level with `target`, like a bubbled event. */
    dispatch(type, target, event = {}) {
      const ev = { target, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...event };
      return Promise.all((docListeners[type] || []).map((fn) => fn(ev))).then(() => ev);
    },
  };
  const timers = [];
  const app = vm.createContext({
    document,
    navigator,
    window: { isSecureContext: true, confirm: () => true, location, matchMedia: () => fakeMedia(false), ...window },
    location,
    fetch: fetch ?? (async () => { throw new Error("no network in tests"); }),
    // `form.formData` (if a test sets it) stands in for the form's own fields.
    FormData: class {
      constructor(form) { this.entries = [...(form?.formData ?? [])]; }
      get data() { return new Map(this.entries); }
      set(k, v) { this.delete(k); this.entries.push([k, v]); }
      append(k, v, filename) { this.entries.push([k, filename === undefined ? v : { blob: v, filename }]); }
      delete(k) { this.entries = this.entries.filter(([key]) => key !== k); }
      getAll(k) { return this.entries.filter(([key]) => key === k).map(([, v]) => v); }
    },
    Image: globals.Image,
    URL: globals.URL ?? URL,
    Error,
    Promise,
    JSON,
    // Timers never fire on their own (so toasts and polling don't keep the test process
    // alive); they're recorded, and a test can fire them with fireTimers().
    setTimeout: (fn, ms) => timers.push({ fn, ms, cleared: false }),
    clearTimeout: (id) => { if (timers[id - 1]) timers[id - 1].cleared = true; },
    AbortController,
    console,
  });
  vm.runInContext(APP_JS, app, { filename: "app/static/app.js" });
  // Let promise chains started by event handlers finish.
  const flush = () => new Promise((resolve) => setImmediate(resolve));
  /** Fire every pending timer set for `ms` milliseconds, as if that time had passed. */
  const fireTimers = (ms) => timers.filter((t) => !t.cleared && t.ms === ms).forEach((t) => { t.cleared = true; t.fn(); });
  return { app, document, flush, timers, fireTimers };
}
