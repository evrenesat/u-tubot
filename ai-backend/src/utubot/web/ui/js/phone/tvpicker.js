// The "which TV" control of the Now on TV strip: a button with the TV's name that opens a list of TVs, plus the
// "Switch to ..." hint for a TV that went quiet. The elements are built once and updated in place (the strip updates
// often, and a rebuild would take the keyboard focus away).

import { h, icon, mount } from "../dom.js";

const MENU_ID = "tv-menu";
const TITLE_ID = "tv-menu-title";
const ITEM_CLASS = "tv-item";

// `host` is the strip (it gets `tv-open` while the list is open, so the list sits above the ask bar).
// `onChoose(deviceOrNull)` applies a choice; `onOpen()` lets the page refresh the list before it is shown.
export function createTvPicker({ host, onChoose, onOpen = () => {}, doc = document }) {
  let model = null;
  let open = false;
  let drawn = "";

  const eyebrow = h("span", { class: "eyebrow", text: "Now on TV" });
  const labelName = h("span", { class: "tv-name" });
  const label = h("span", { class: "tv-label", hidden: true }, icon("tv"), labelName);
  const nameEl = h("span", { class: "tv-name" });
  const autoEl = h("span", { class: "tv-auto", text: "Auto" });
  const trigger = h("button", { type: "button", class: "tv-btn", hidden: true, "aria-expanded": "false", "aria-controls": MENU_ID }, icon("tv"), nameEl, autoEl, h("span", { class: "tv-chev" }, icon("up")));
  const list = h("ul", { class: "tv-list", "aria-labelledby": TITLE_ID });
  const menu = h("div", { id: MENU_ID, class: "tv-menu", hidden: true }, h("p", { class: "eyebrow", id: TITLE_ID, text: "Follow which TV" }), list);
  const root = h("div", { class: "tv-pick" }, eyebrow, label, trigger, menu);

  const switchButton = h("button", { type: "button", class: "tv-switch" });
  const hint = h("div", { class: "tv-hint", hidden: true }, switchButton);

  const items = () => [...list.querySelectorAll("." + ITEM_CLASS)];

  function choose(id) {
    close(true);
    onChoose(id);
  }

  function drawItems() {
    const signature = JSON.stringify(model.items);
    if (signature === drawn) return;
    drawn = signature;
    const keep = doc.activeElement && doc.activeElement.dataset ? doc.activeElement.dataset.id : undefined;
    mount(
      list,
      model.items.map((item) =>
        h(
          "li",
          null,
          h(
            "button",
            { type: "button", class: `${ITEM_CLASS} ${item.kind}${item.selected ? " on" : ""}`, dataset: { id: item.id || "", level: item.level }, "aria-current": item.selected ? "true" : null, onclick: () => choose(item.id) },
            h("span", { class: "tv-dot", "aria-hidden": "true" }),
            h("span", { class: "tv-item-name", text: item.name }),
            h("span", { class: "tv-item-fresh", text: item.fresh }),
            h("span", { class: "tv-item-check" }, item.selected ? icon("check") : null),
            h("span", { class: "tv-item-detail", text: item.detail }),
          ),
        ),
      ),
    );
    if (open && keep !== undefined) {
      const same = items().find((el) => el.dataset.id === keep);
      if (same) same.focus();
    }
  }

  function show() {
    if (open || !model || !model.interactive) return;
    onOpen();
    open = true;
    trigger.setAttribute("aria-expanded", "true");
    menu.hidden = false;
    host.classList.add("tv-open");
    drawn = "";
    drawItems();
    const target = items().find((el) => el.classList.contains("on")) || items()[0];
    if (target) target.focus();
  }

  function close(refocus) {
    if (!open) return;
    open = false;
    trigger.setAttribute("aria-expanded", "false");
    menu.hidden = true;
    host.classList.remove("tv-open");
    if (refocus) trigger.focus();
  }

  trigger.addEventListener("click", () => (open ? close(true) : show()));

  menu.addEventListener("keydown", (event) => {
    const all = items();
    const at = all.indexOf(doc.activeElement);
    const go = (index) => {
      event.preventDefault();
      if (all.length) all[(index + all.length) % all.length].focus();
    };
    if (event.key === "ArrowDown") go(at + 1);
    else if (event.key === "ArrowUp") go(at < 0 ? all.length - 1 : at - 1);
    else if (event.key === "Home") go(0);
    else if (event.key === "End") go(all.length - 1);
  });

  doc.addEventListener("keydown", (event) => {
    if (open && event.key === "Escape") {
      event.preventDefault();
      close(true);
    }
  });
  doc.addEventListener("pointerdown", (event) => {
    if (open && !root.contains(event.target)) close(false);
  });
  doc.addEventListener("focusin", (event) => {
    if (open && !root.contains(event.target)) close(false);
  });

  switchButton.addEventListener("click", () => {
    if (model && model.offline && model.offline.switchTo) onChoose(model.offline.switchTo.device);
  });

  function update(next) {
    model = next;
    const known = model.count > 0;
    eyebrow.hidden = known;
    label.hidden = !(known && !model.interactive);
    trigger.hidden = !model.interactive;
    if (known) {
      labelName.textContent = model.label;
      nameEl.textContent = model.label;
    }
    autoEl.hidden = !model.auto;
    if (!model.interactive) close(false);
    else {
      trigger.setAttribute("aria-label", `${model.label}${model.auto ? ", chosen automatically" : ""}. Choose which TV to follow`);
      if (open) drawItems();
    }
    const target = model.offline && model.offline.switchTo;
    hint.hidden = !target;
    if (target) switchButton.textContent = `Switch to ${target.name}`;
  }

  return { root, hint, update, close, isOpen: () => open };
}
