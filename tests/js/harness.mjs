// Loads app/static/app.js into a sandbox with a small fake DOM, so its functions
// and event listeners can be tested with Node's built-in test runner. No browser,
// no npm packages. app.js is a classic script: its top-level function declarations
// become properties of the sandbox, e.g. `app.sourceKind(...)`.
import { readFileSync } from "node:fs";
import vm from "node:vm";

const APP_JS = readFileSync(new URL("../../app/static/app.js", import.meta.url), "utf8");

/** A stand-in for a DOM element: just the parts app.js uses. */
export class FakeElement {
  constructor({ selectors = [], attrs = {}, value = "", text = "", hidden = false, children = {} } = {}) {
    this.selectors = selectors; // what matches() / closest() answer true for
    this.attrs = { ...attrs };
    this.value = value;
    this.textContent = text;
    this.hidden = hidden;
    this.disabled = false;
    this.dataset = {};
    this.children = children; // selector -> FakeElement, for querySelector
    this.parent = null;
    for (const child of Object.values(children)) child.parent = this;
    this.listeners = {};
    this.focused = false;
    this.selected = false;
    this.style = {};
    const classes = new Set((attrs.class || "").split(/\s+/).filter(Boolean));
    this.classList = {
      add: (c) => classes.add(c),
      remove: (c) => classes.delete(c),
      contains: (c) => classes.has(c),
      toggle: (c, on = !classes.has(c)) => (on ? classes.add(c) : classes.delete(c), on),
      replace: (a, b) => classes.delete(a) && (classes.add(b), true),
      toString: () => [...classes].join(" "),
    };
  }
  getAttribute(name) { return name in this.attrs ? this.attrs[name] : null; }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  removeAttribute(name) { delete this.attrs[name]; }
  hasAttribute(name) { return name in this.attrs; }
  matches(selector) { return this.selectors.includes(selector); }
  closest(selector) { return this.matches(selector) ? this : (this.parent?.closest(selector) ?? null); }
  querySelector(selector) { return this.children[selector] ?? null; }
  querySelectorAll(selector) { return this.children[selector] ? [this.children[selector]] : []; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  focus() { this.focused = true; }
  select() { this.selected = true; }
  setSelectionRange() { this.selected = true; }
  remove() { this.removed = true; }
  submit() { this.submitted = true; }
  append() {}
  /** Run this element's own listeners for `type`; returns their promises. */
  dispatch(type, event = {}) {
    const ev = { target: this, preventDefault() { this.defaultPrevented = true; }, ...event };
    return Promise.all((this.listeners[type] || []).map((fn) => fn(ev)));
  }
}

/**
 * Run app.js against a fake page.
 *   elements: selector -> FakeElement, answered by document.querySelector
 *   navigator, fetch, window: overrides for those globals
 *   execCommand: document.execCommand (the plain-http copy fallback); fails by default
 *   location: the page's location (window.location is the same object)
 * Returns { app, document, flush }: `app` holds app.js's functions; `document.dispatch`
 * runs document-level listeners (app.js delegates most events to document).
 */
export function loadApp({
  elements = {}, all = {}, navigator = {}, fetch, window = {}, execCommand = () => false,
  location = { pathname: "/", search: "", href: "" },
} = {}) {
  const docListeners = {};
  const document = {
    querySelector: (s) => elements[s] ?? null,
    querySelectorAll: (s) => all[s] ?? (elements[s] ? [elements[s]] : []),
    addEventListener: (type, fn) => (docListeners[type] ||= []).push(fn),
    createElement: () => new FakeElement(),
    body: new FakeElement(),
    visibilityState: "visible",
    execCommand,
    /** Dispatch `type` at document level with `target`, like a bubbled event. */
    dispatch(type, target, event = {}) {
      const ev = { target, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...event };
      return Promise.all((docListeners[type] || []).map((fn) => fn(ev))).then(() => ev);
    },
  };
  const app = vm.createContext({
    document,
    navigator,
    window: { isSecureContext: true, confirm: () => true, location, ...window },
    location,
    fetch: fetch ?? (async () => { throw new Error("no network in tests"); }),
    FormData: class { constructor() { this.data = new Map(); } set(k, v) { this.data.set(k, v); } },
    URL,
    Error,
    Promise,
    JSON,
    // Timers never fire, so toasts and polling don't keep the test process alive.
    setTimeout: () => 0,
    clearTimeout: () => {},
    console,
  });
  vm.runInContext(APP_JS, app, { filename: "app/static/app.js" });
  // Let promise chains started by event handlers finish.
  const flush = () => new Promise((resolve) => setImmediate(resolve));
  return { app, document, flush };
}
