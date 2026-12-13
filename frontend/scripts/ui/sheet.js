import { h, icon } from "../lib/dom.js";

let active = null;
// Sheet stack: pickers (category / date) open on top of the quick-add sheet and
// must NOT destroy it. Only opening a *root* sheet closes the whole stack.
const stack = [];

/**
 * Bottom sheet with focus trap, scrim, Escape/Back handling (Telegram
 * BackButton) and scroll locking. Returns a handle { el, close }.
 */
export function openSheet({ title, onClose, labelledBy, nested = false } = {}) {
  // Root sheets replace whatever is open; nested pickers stack on top.
  if (!nested) {
    while (stack.length) stack[stack.length - 1].close(true);
  }
  const parent = stack.length ? stack[stack.length - 1] : null;
  const root = document.getElementById("sheet-root");
  if (!root) throw new Error("sheet root missing");
  const prevFocus = document.activeElement;

  const closeBtn = h("button", { class: "icon-btn", type: "button", "aria-label": "بستن" }, icon("close", 20));
  const head = h(
    "div",
    { class: "sheet-head" },
    h("div", { class: "sheet-title", id: labelledBy || "sheet-title" }, title || ""),
    closeBtn
  );
  const body = h("div", { class: "sheet-body" });
  const foot = h("div", { class: "sheet-foot", hidden: true });
  const grip = h("button", { class: "sheet-grip", type: "button", "aria-label": "بستن" });

  const panel = h(
    "div",
    { class: "sheet", role: "dialog", "aria-modal": "true", "aria-labelledby": labelledBy || "sheet-title" },
    grip, head, body, foot
  );
  const scrim = h("div", { class: "sheet-scrim" });
  root.appendChild(scrim);
  root.appendChild(panel);
  requestAnimationFrame(() => {
    scrim.classList.add("show");
    panel.classList.add("show");
  });
  document.body.style.overflow = "hidden";

  const previousFocus = prevFocus;
  const handler = {
    el: panel,
    body,
    foot,
    setFoot(...children) {
      foot.hidden = false;
      foot.replaceChildren(...children);
    },
    close(silent = false) {
      if (handler._closed) return;
      handler._closed = true;
      document.removeEventListener("keydown", onKey);
      scrim.classList.remove("show");
      panel.classList.remove("show");
      setTimeout(() => { scrim.remove(); panel.remove(); }, 240);
      const idx = stack.indexOf(handler);
      if (idx !== -1) stack.splice(idx, 1);
      active = stack.length ? stack[stack.length - 1] : null;
      // Body scroll stays locked while any sheet is still open.
      if (!stack.length) document.body.style.overflow = "";
      document.body.classList.toggle("sheet-open", stack.length > 0);
      try {
        // Telegram's BackButton supports a single handler: the top sheet owns it.
        const wa = window.Telegram?.WebApp;
        if (wa?.BackButton && wa.BackButton.onClick) {
          wa.BackButton.offClick instanceof Function && wa.BackButton.offClick(handler._onBack);
        }
        if (stack.length) {
          const below = stack[stack.length - 1];
          wa?.BackButton?.show?.();
          wa?.BackButton?.onClick?.(below._onBack);
        } else {
          wa?.BackButton?.hide?.();
        }
      } catch { /* ignore */ }
      // Focus returns to the page only when the whole stack is gone; restoring it
      // inside the closing picker used to fling the user out of the quick-add
      // sheet (focus landed on a now-detached button).
      if (!stack.length && previousFocus && previousFocus.focus) previousFocus.focus();
      if (!silent && onClose) onClose();
    },
    _closed: false,
    _onBack: null,
    parent,
  };
  handler._onBack = () => handler.close();

  const onKey = (e) => {
    // Only the topmost sheet reacts; otherwise Escape closed the picker *and*
    // the form underneath in a single keypress.
    if (handler._closed) return;
    if (e.key === "Escape") {
      if (stack[stack.length - 1] !== handler) return;
      e.preventDefault();
      e.stopPropagation();
      handler.close();
      return;
    }
    if (e.key === "Tab") {
      // Same rule for the focus trap: only the top sheet may cycle focus.
      if (stack[stack.length - 1] !== handler) return;
      const focusables = panel.querySelectorAll(
        'button:not([disabled]), input:not([disabled]), select, textarea, a[href], [tabindex]:not([tabindex="-1"])'
      );
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  };
  document.addEventListener("keydown", onKey);
  closeBtn.addEventListener("click", () => handler.close());
  grip.addEventListener("click", () => handler.close());
  scrim.addEventListener("click", () => handler.close());

  try {
    const wa = window.Telegram?.WebApp;
    if (wa?.BackButton) {
      wa.BackButton.show();
      wa.BackButton.onClick(handler._onBack);
    }
  } catch { /* ignore */ }

  stack.push(handler);
  active = handler;
  document.body.classList.add("sheet-open");
  return handler;
}

export function closeActiveSheet() {
  if (active) active.close(true);
}

/** True while any sheet (including pickers) is open. */
export function hasOpenSheet() {
  return stack.length > 0;
}
