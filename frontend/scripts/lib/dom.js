// Safe DOM construction. All user-controlled content goes through text nodes —
// never innerHTML. Attribute names are allow-listed.
const SVG_NS = "http://www.w3.org/2000/svg";
const ALLOWED_ATTR = /^(class|id|type|value|placeholder|title|aria-[\w-]+|data-[\w-]+|role|tabindex|disabled|hidden|for|name|autocomplete|inputmode|enterkeyhint|maxlength|rows|cols|style|width|height|viewBox|d|fill|stroke|stroke-width|stroke-linecap|stroke-linejoin|opacity|href|x|y|rx|ry|cx|cy|r|transform)$/;

function setAttrs(el, attrs = {}) {
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    // Event handlers: only real functions, never inline handler strings (CSP-safe).
    if (k.startsWith("on") && typeof v === "function") {
      el.addEventListener(k.slice(2).toLowerCase(), v);
      continue;
    }
    if (!ALLOWED_ATTR.test(k)) continue;
    if (k === "style") { el.setAttribute("style", String(v)); continue; }
    el.setAttribute(k, v === true ? "" : String(v));
  }
}

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  setAttrs(el, attrs);
  append(el, children);
  return el;
}

export function s(tag, attrs = {}, ...children) {
  const el = document.createElementNS(SVG_NS, tag);
  setAttrs(el, attrs);
  append(el, children);
  return el;
}

function append(el, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    if (child instanceof Node) el.appendChild(child);
    else el.appendChild(document.createTextNode(String(child)));
  }
}

export function icon(name, size = 20, cls = "") {
  const svg = s("svg", { width: size, height: size, class: cls, "aria-hidden": "true" });
  const use = s("use", { href: `#i-${name}` });
  svg.appendChild(use);
  return svg;
}

export function clear(el) {
  while (el.firstChild) el.removeChild(el.firstChild);
  return el;
}

export function frag(...children) {
  const f = document.createDocumentFragment();
  append(f, children);
  return f;
}

export function escapeForAttr(text) {
  return String(text).replace(/["<>&]/g, (c) => ({ '"': "&quot;", "<": "&lt;", ">": "&gt;", "&": "&amp;" }[c]));
}
