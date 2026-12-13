// Same-origin API client: Bearer token (sessionStorage) + always-present
// `X-Taraz-Client` header (server-side CSRF guard). Never sends a user id.
import { state, setState } from "./state.js";

const BASE = "/api";
const TOKEN_KEY = "taraz.session.v1";

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message || "خطا در ارتباط با سرور");
    this.status = status;
    this.code = code;
  }
}

export function loadToken() {
  try {
    const token = sessionStorage.getItem(TOKEN_KEY);
    if (token) state.token = token;
    return token;
  } catch {
    return null;
  }
}

export function saveToken(token) {
  state.token = token;
  try { sessionStorage.setItem(TOKEN_KEY, token); } catch { /* private mode */ }
}

export function clearToken() {
  state.token = null;
  try { sessionStorage.removeItem(TOKEN_KEY); } catch { /* ignore */ }
}

const authErrorListeners = new Set();
export function onAuthError(fn) { authErrorListeners.add(fn); }
function fireAuthError(err) {
  for (const fn of authErrorListeners) { try { fn(err); } catch { /* ignore */ } }
}

function authHeaders(extra = {}) {
  const headers = { "X-Taraz-Client": "web", ...extra };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  return headers;
}

export async function api(path, { method = "GET", body, signal, timeout = 20000 } = {}) {
  const headers = authHeaders();
  if (body !== undefined) headers["Content-Type"] = "application/json";

  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeout);
  const abortOuter = () => ctrl.abort();
  if (signal) signal.addEventListener("abort", abortOuter, { once: true });

  let res;
  try {
    res = await fetch(BASE + path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "same-origin",
      signal: ctrl.signal,
      cache: "no-store",
    });
  } catch (err) {
    setState({ online: false }, "offline");
    // A dead tunnel URL answers with the provider's HTML "No tunnel here" page,
    // which fetch rejects as network. After a reconnect the tunnel has a NEW
    // address, so this old tab can never recover by itself: app.js listens for
    // this signal and tells the user to reopen from the bot button.
    try { window.dispatchEvent(new Event("taraz:offline")); } catch { /* ignore */ }
    throw new ApiError(0, "network", "اتصال به سرور قطع است. اتصال اینترنت/پراکسی را بررسی کنید.");
  } finally {
    clearTimeout(timer);
    if (signal) signal.removeEventListener("abort", abortOuter);
  }
  if (!state.online) setState({ online: true }, "online");

  let data = null;
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) {
    try { data = await res.json(); } catch { data = null; }
  }
  if (!res.ok) {
    const code = data?.error?.code || "http_" + res.status;
    const message = data?.error?.message || "خطایی رخ داد؛ دوباره تلاش کنید.";
    const err = new ApiError(res.status, code, message);
    if (res.status === 401) fireAuthError(err);
    throw err;
  }
  return data;
}

export async function apiBlob(path) {
  let res;
  try {
    res = await fetch(BASE + path, {
      headers: authHeaders(),
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "network", "اتصال به سرور قطع است.");
  }
  if (!res.ok) {
    let message = "دانلود ناموفق بود.";
    try { const d = await res.json(); message = d?.error?.message || message; } catch { /* ignore */ }
    throw new ApiError(res.status, "export", message);
  }
  return res.blob();
}
