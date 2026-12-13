import { h, icon } from "../lib/dom.js";

export function toast(message, type = "ok", { duration = 3200 } = {}) {
  const root = document.getElementById("toast-root");
  if (!root) return () => {};
  // Keep the stack small and fresh.
  while (root.children.length >= 2) root.firstElementChild.remove();
  const el = h(
    "div",
    { class: `toast toast-${type}`, role: type === "error" ? "alert" : "status" },
    icon(type === "error" ? "alert" : "check", 18),
    h("span", {}, message)
  );
  root.appendChild(el);
  const remove = () => {
    el.classList.add("toast-out");
    setTimeout(() => el.remove(), 220);
  };
  const timer = setTimeout(remove, duration);
  el.addEventListener("click", () => { clearTimeout(timer); remove(); });
  return remove;
}
