// Just enough of a browser for skyblock/web/app.js to run in Node: elements, events, storage
// and a fetch that serves a built site folder. No layout, so it finds script errors and
// wrong text, not visual problems.

import { readFileSync } from "node:fs";
import { join } from "node:path";

class FakeNode {
  remove() {
    if (this.parent) this.parent.children.splice(this.parent.children.indexOf(this), 1);
    this.parent = null;
  }
}

class FakeText extends FakeNode {
  constructor(text) {
    super();
    this.text = text;
  }

  get textContent() {
    return this.text;
  }
}

class FakeClassList {
  constructor(element) {
    this.element = element;
  }

  names() {
    return (this.element.attributes.class || "").split(" ").filter(Boolean);
  }

  contains(name) {
    return this.names().includes(name);
  }

  add(name) {
    if (!this.contains(name)) this.element.className = [...this.names(), name].join(" ");
  }

  remove(name) {
    this.element.className = this.names().filter((n) => n !== name).join(" ");
  }

  toggle(name, force = !this.contains(name)) {
    if (force) this.add(name);
    else this.remove(name);
  }
}

class FakeElement extends FakeNode {
  constructor(tag) {
    super();
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.attributes = {};
    this.listeners = {};
    this.dataset = {};
    this.style = {};
    this.classList = new FakeClassList(this);
    this.value = "";
    this.checked = false;
    this.disabled = false;
    this.hidden = false;
  }

  append(...items) {
    for (const item of items) {
      const node = item instanceof FakeNode ? item : new FakeText(String(item));
      node.remove();
      node.parent = this;
      this.children.push(node);
    }
  }

  replaceChildren(...items) {
    for (const child of this.children) child.parent = null;
    this.children = [];
    this.append(...items);
  }

  replaceWith(node) {
    const siblings = this.parent.children;
    node.remove();
    siblings[siblings.indexOf(this)] = node;
    node.parent = this.parent;
    this.parent = null;
  }

  setAttribute(name, value) {
    this.attributes[name] = String(value);
    if (name === "hidden") this.hidden = true;
    if (name.startsWith("data-")) {
      this.dataset[name.slice(5).replace(/-(\w)/g, (_, c) => c.toUpperCase())] = String(value);
    }
  }

  getAttribute(name) {
    return this.attributes[name] ?? null;
  }

  get className() {
    return this.attributes.class || "";
  }

  set className(value) {
    this.attributes.class = value;
  }

  get textContent() {
    return this.children.map((child) => child.textContent).join("");
  }

  set textContent(value) {
    this.replaceChildren(String(value));
  }

  addEventListener(type, listener) {
    (this.listeners[type] ||= []).push(listener);
  }

  // Calls the listeners and returns their results, so tests can await async ones.
  dispatch(type, extra = {}) {
    const event = { type, target: this, currentTarget: this, preventDefault() {}, ...extra };
    return Promise.all((this.listeners[type] || []).map((listener) => listener(event)));
  }

  click() {
    return this.dispatch("click");
  }

  getBoundingClientRect() {
    return { left: 0, top: 0, width: 860, height: 300 };
  }

  get offsetWidth() {
    return 160;
  }

  *walk() {
    for (const child of this.children) {
      if (child instanceof FakeElement) {
        yield child;
        yield* child.walk();
      }
    }
  }

  // Tag names, "#id" and ".class", one level or "ancestor descendant".
  querySelectorAll(selector) {
    const parts = selector.trim().split(/\s+/);
    const matches = (node, part) => part.startsWith("#") ? node.attributes.id === part.slice(1)
      : part.startsWith(".") ? node.classList.contains(part.slice(1))
      : node.tagName === part.toUpperCase();
    let found = [this];
    for (const part of parts) {
      found = [...new Set(found.flatMap((node) => [...node.walk()].filter((n) => matches(n, part))))];
    }
    return found;
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }
}

function element(tag, attributes = {}, ...children) {
  const node = new FakeElement(tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

// Installs the fake browser as globals. Returns the handles tests need.
export function installBrowser(siteFolder) {
  const remember = element("input", { id: "remember", type: "checkbox" });
  remember.checked = true;
  const body = element("body", {},
    element("header", {}, element("nav", { id: "tabs" }), element("span", { id: "status" }),
            element("button", { id: "refresh" }), element("button", { id: "workbook" }),
            element("button", { id: "lock" })),
    element("div", { id: "setup" }),
    element("div", { id: "banner", hidden: "" }),
    element("div", { id: "notice", hidden: "" }),
    element("main", { id: "page" },
            element("form", { id: "login" }, element("input", { id: "password" }), remember,
                    element("button", { type: "submit" }), element("p", { id: "login-message" }))));
  const html = element("html", {}, body);
  const storage = new Map();
  const windowListeners = {};
  const fetched = [];
  const unreachable = new Set();   // addresses whose fetch fails, as when offline

  Object.assign(globalThis, {
    Node: FakeNode,
    document: {
      title: "",
      body,
      createElement: (tag) => new FakeElement(tag),
      createElementNS: (_, tag) => new FakeElement(tag),
      getElementById: (id) => html.querySelector(`#${id}`),
      querySelector: (selector) => html.querySelector(selector),
      querySelectorAll: (selector) => html.querySelectorAll(selector),
    },
    window: {
      addEventListener: (type, listener) => { windowListeners[type] = listener; },
      scrollTo() {},
    },
    location: { hash: "", reload() {} },
    history: { replaceState: (_, __, url) => { globalThis.location.hash = url; } },
    localStorage: {
      getItem: (name) => storage.get(name) ?? null,
      setItem: (name, value) => storage.set(name, String(value)),
      removeItem: (name) => storage.delete(name),
    },
    // No IndexedDB here: remembering the key fails quietly, as in a private window.
    indexedDB: {
      open() {
        const request = { error: new Error("no IndexedDB") };
        queueMicrotask(() => request.onerror?.());
        return request;
      },
    },
    fetch: async (name) => {
      fetched.push(name);
      if (unreachable.has(name)) throw new TypeError("Failed to fetch");
      // Hypixel's Bazaar is served from bazaar.json in the site folder, when a test puts one there.
      const file = name.startsWith("https://api.hypixel.net/") ? "bazaar.json" : name;
      const bytes = readFileSync(join(siteFolder, file));
      return { ok: true, status: 200,
               json: async () => JSON.parse(bytes.toString("utf-8")),
               arrayBuffer: async () => bytes.buffer.slice(bytes.byteOffset,
                                                           bytes.byteOffset + bytes.byteLength) };
    },
  });

  return {
    body,
    page: () => html.querySelector("#page"),
    byId: (id) => html.querySelector(`#${id}`),
    fetched,
    unreachable,
    // Goes to a page the way a click on a tab or link does.
    go(hash) {
      globalThis.location.hash = hash;
      windowListeners.hashchange();
    },
  };
}
