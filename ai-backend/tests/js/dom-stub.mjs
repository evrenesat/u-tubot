// A minimal DOM stand-in so the web UI's ES modules can render under `node --test` without a browser.
// Only the surface the pages actually use is implemented; it is not a DOM and not a test of one.

// The focused node is shared across nodes and documents: a node created after the page mounts (a list item, an answer
// row) still moves focus, and `fakeDocument`'s `activeElement` reflects it, like a real document.
let focused = null;

class Node {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase();
    this.children = [];
    this.attributes = {};
    this.listeners = {};
    this.dataset = {};
    this.style = {};
    this._class = new Set();
    this._text = null;
    this.value = "";
    this.checked = false;
    this.disabled = false;
    this.selected = false;
    this.type = "";
    this.min = undefined;
    this.max = undefined;
    this.step = undefined;
    this.readOnly = false;
    this.htmlFor = null;
    this._parent = null;
  }

  get firstChild() {
    return this.children[0] || null;
  }

  get textContent() {
    if (this._text !== null) return this._text;
    return this.children.map((c) => c.textContent).join("");
  }

  set textContent(value) {
    this._text = String(value);
    this.children = [];
  }

  get className() {
    return [...this._class].join(" ");
  }

  set className(value) {
    this._class = new Set(String(value).split(/\s+/).filter(Boolean));
  }

  setAttribute(name, value) {
    this.attributes[name] = value === true ? "" : String(value);
    if (name === "class") this.className = value;
  }

  appendChild(kid) {
    kid._parent = this;
    this.children.push(kid);
    return kid;
  }

  removeChild(kid) {
    const i = this.children.indexOf(kid);
    if (i !== -1) this.children.splice(i, 1);
    return kid;
  }

  addEventListener(type, fn) {
    this.listeners[type] = fn;
  }

  dispatch(type, event = { preventDefault: () => {} }) {
    const fn = this.listeners[type];
    if (fn) fn(event);
  }

  focus() {
    focused = this;
  }

  contains(other) {
    return other === this || [...this.descendants()].includes(other);
  }

  // All descendants in document order (pre-order), like a real subtree walk.
  *descendants() {
    for (const child of this.children) {
      yield child;
      if (child && typeof child.descendants === "function") yield* child.descendants();
    }
  }

  // A real selector is more than the stub needs: `.class` and a tag name are enough for the phone pages and their tests.
  matches(selector) {
    if (!selector) return false;
    if (selector[0] === ".") {
      const name = selector.slice(1);
      return this.className.split(" ").includes(name);
    }
    return this.tagName.toLowerCase() === selector.toLowerCase();
  }

  querySelectorAll(selector) {
    return [...this.descendants()].filter((node) => node.matches(selector));
  }

  querySelector(selector) {
    return this.descendants().find((node) => node.matches(selector)) || null;
  }

  replaceChildren(...kids) {
    this.children = [];
    for (const kid of kids) {
      if (kid === null || kid === undefined || kid === false) continue;
      this.appendChild(kid);
    }
  }

  remove() {
    if (this._parent) this._parent.removeChild(this);
  }

  get classList() {
    return {
      add: (name) => this._class.add(name),
      remove: (name) => this._class.delete(name),
      contains: (name) => this._class.has(name),
    };
  }
}

class CustomEvent {
  constructor(type) {
    this.type = type;
  }
}

const document = {
  createElement: (tag) => new Node(tag),
  createElementNS: (_ns, tag) => new Node(tag),
  createTextNode: (text) => {
    const n = new Node("#text");
    n._text = String(text);
    return n;
  },
  getElementById: () => null,
  querySelectorAll: () => [],
};

const window = {
  dispatchEvent: () => {},
  confirm: () => false,
};

globalThis.Node = Node;
globalThis.document = document;
globalThis.window = window;
globalThis.CustomEvent = CustomEvent;

// The focused node lives here so a node created after the picker mounts (a list item) moves the same focus state the
// tests read back through `doc.activeElement`; each fake document resets it on creation.
export const focusState = {
  get node() {
    return focused;
  },
  set node(node) {
    focused = node;
  },
};

export { Node };
