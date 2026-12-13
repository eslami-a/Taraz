import { h } from "../lib/dom.js";

let openCount = 0;

/**
 * Promise-based confirm dialog. Resolves true only on explicit confirmation.
 * Destructive actions use danger styling; the cancel button is focused safely.
 */
export function confirmDialog({ title, message, confirmText = "تأیید", cancelText = "انصراف", danger = false }) {
  return new Promise((resolve) => {
    const prevFocus = document.activeElement;
    const root = document.getElementById("dialog-root");
    if (!root) { resolve(false); return; }
    openCount += 1;

    const close = (result) => {
      scrim.remove();
      document.removeEventListener("keydown", onKey);
      openCount = Math.max(0, openCount - 1);
      if (prevFocus && prevFocus.focus) prevFocus.focus();
      resolve(result);
    };

    const onKey = (e) => {
      if (e.key === "Escape") { e.preventDefault(); close(false); }
      if (e.key === "Tab") {
        const focusables = dlg.querySelectorAll("button");
        const first = focusables[0], last = focusables[focusables.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };

    const confirmBtn = h("button", { class: `btn ${danger ? "btn-danger" : "btn-primary"}`, type: "button" }, confirmText);
    const cancelBtn = h("button", { class: "btn btn-ghost", type: "button" }, cancelText);
    confirmBtn.addEventListener("click", () => close(true));
    cancelBtn.addEventListener("click", () => close(false));

    const dlg = h(
      "div",
      { class: "dlg", role: "alertdialog", "aria-modal": "true", "aria-label": title },
      h("h2", {}, title),
      h("p", {}, message),
      h("div", { class: "dlg-actions" }, cancelBtn, confirmBtn)
    );
    const scrim = h("div", { class: "dlg-scrim" }, dlg);
    scrim.addEventListener("click", (e) => { if (e.target === scrim) close(false); });
    root.appendChild(scrim);
    document.addEventListener("keydown", onKey);
    cancelBtn.focus();
  });
}

export function hasOpenDialog() {
  return openCount > 0;
}
