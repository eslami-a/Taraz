// Taraz frontend bootstrap: Telegram bridge, auth, routing, shortcuts.
import { state, initDates, subscribe, setState } from "./lib/state.js";
import { api, loadToken, saveToken, clearToken, onAuthError, ApiError } from "./lib/api.js";
import { h, icon } from "./lib/dom.js";
import { initTheme, applyTheme, toggleTheme, getPreference } from "./theme.js";
import { state as appState } from "./lib/state.js";
import { toast } from "./ui/toast.js";
import { openQuickAdd } from "./ui/quickadd.js";
import { renderDashboard } from "./views/dashboard.js";
import { renderTransactions } from "./views/transactions.js";
import { renderReports } from "./views/reports.js";
import { renderSettings } from "./views/settings.js";

const boot = document.getElementById("boot");
const gate = document.getElementById("gate");
const app = document.getElementById("app");
const bootStatus = document.getElementById("boot-status");

const views = {
  dashboard: { el: document.getElementById("view-dashboard"), render: renderDashboard },
  transactions: { el: document.getElementById("view-transactions"), render: renderTransactions },
  reports: { el: document.getElementById("view-reports"), render: renderReports },
  settings: { el: document.getElementById("view-settings"), render: renderSettings },
};

let authAttempts = 0;
let telegram = null;
let gateShown = false;

// ------------------------------------------------------------------ Telegram
function initTelegram() {
  const wa = window.Telegram?.WebApp;
  if (!wa) return { insideTelegram: false };
  try {
    wa.ready();
    wa.expand?.();
    wa.disableVerticalSwipes?.();
    wa.enableClosingConfirmation?.();
    wa.setHeaderColor?.("#f4f1ea");
    document.documentElement.classList.add("tg-webapp");
  } catch { /* ignore */ }
  telegram = wa;
  const platform = wa.platform || "unknown";
  const hasInitData = typeof wa.initData === "string" && wa.initData.length > 0;
  return { insideTelegram: hasInitData || platform === "weba" || platform === "android" || platform === "ios" || platform === "tdesktop", platform, hasInitData };
}

// --------------------------------------------------------------------- boot
async function bootApp() {
  initTheme();
  initDates();
  window.__tarazStart = performance.now();

  const tg = initTelegram();
  bootStatus.textContent = "در حال بررسی ورود…";

  const savedToken = loadToken();
  if (savedToken) {
    try {
      await hydrate();
      showApp();
      return;
    } catch (err) {
      clearToken();
      if (!tg) { /* fall through to gate */ }
    }
  }

  await authenticate(tg);
}

async function authenticate(tg) {
  const initData = tg?.hasInitData ? telegram.initData : "";
  bootStatus.textContent = "در حال ورود با حساب تلگرام…";

  // Health check first (friendly diagnostics).
  let health = null;
  try {
    health = await api("/health");
  } catch {
    showGate("سرور در دسترس نیست", "اتصال برقرار نشد. پنجرهٔ START.bat را باز و دوباره تلاش کنید.", { retry: true });
    return;
  }
  const apiHealthy = health && health.ok !== false;
  if (!apiHealthy) {
    showGate("پایگاه‌داده آماده نیست", "پنجرهٔ START.bat را بررسی کنید و دوباره تلاش کنید.", { retry: true, demo: Boolean(health?.demo_mode) });
    return;
  }

  if (!initData) {
    // Outside Telegram or a client that did not provide initData.
    const demoAllowed = health.demo_mode;
    showGate(
      "ورود از داخل تلگرام",
      "این صفحه را از دکمهٔ ربات تلگرام باز کنید. برای پیش‌نمایش روی همین کامپیوتر، «نمایش محلی» را بزنید.",
      { retry: true, demo: demoAllowed }
    );
    return;
  }

  try {
    const res = await api("/auth", { method: "POST", body: { init_data: initData } });
    saveToken(res.token);
    state.user = res.user;
    state.categories = res.categories;
    setState({ demo: res.demo }, "auth");
    setThemeFromUser(res.user.theme);
    await hydrate();
    showApp();
  } catch (err) {
    authAttempts += 1;
    const code = err instanceof ApiError ? err.code : null;
    const message = err instanceof ApiError ? err.message : "ورود ناموفق بود.";
    const retryable = !(err instanceof ApiError) || err.status >= 500 || code === "network";

    if (code === "no_bot_token") {
      // Server-side setup problem, not the user's fault. Short and actionable.
      showGate(
        "ربات هنوز تنظیم نشده",
        "برنامه بدون توکن ربات اجرا شده است. پنجره را ببندید و برنامه را با توکن دوباره اجرا کنید.",
        { retry: true, demo: Boolean(health?.demo_mode) }
      );
      return;
    }
    if (code === "expired") {
      showGate("نشست منقضی شد", "مینی‌اپ را ببندید و از دکمهٔ ربات دوباره باز کنید.", { retry: false });
      return;
    }
    showGate("ورود ناموفق بود", message, {
      retry: retryable || authAttempts < 2,
      demo: Boolean(health?.demo_mode) && !telegram?.initData?.length,
    });
    if (telegram) {
      const extra = document.getElementById("gate-extra");
      if (extra) {
        extra.hidden = false;
        extra.textContent = "اگر ادامه داشت، مینی‌اپ را ببندید و دوباره باز کنید.";
      }
    }
  }
}

function setThemeFromUser(theme) {
  if (!theme) return;
  try {
    const stored = getPreference();
    if (stored !== theme) {
      localStorage.setItem("taraz.theme", theme);
    }
    applyTheme(theme);
  } catch { /* ignore */ }
}

async function hydrate() {
  const me = await api("/me");
  state.user = me.user;
  state.categories = me.categories;
  state.limits = me.limits || state.limits;
  setState({ demo: me.demo, todayStr: me.today }, "me");
  setThemeFromUser(me.user.theme);
  window.__tarazToday = me.today;
}

// ---------------------------------------------------------------- gate / app
function showGate(title, message, { retry = false, demo = false } = {}) {
  boot.hidden = true;
  app.hidden = true;
  gate.hidden = false;
  gateShown = true;
  document.getElementById("gate-title").textContent = title;
  document.getElementById("gate-message").textContent = message;
  const retryBtn = document.getElementById("gate-retry");
  const demoBtn = document.getElementById("gate-demo");
  retryBtn.hidden = !retry;
  demoBtn.hidden = !demo;
  retryBtn.onclick = () => {
    gate.hidden = true;
    boot.hidden = false;
    bootStatus.textContent = "در حال تلاش دوباره…";
    bootApp();
  };
  demoBtn.onclick = () => demoLogin(demoBtn);
}

async function demoLogin(btn) {
  btn.disabled = true;
  btn.textContent = "در حال ورود…";
  try {
    const res = await api("/auth", { method: "POST", body: { demo: true } });
    saveToken(res.token);
    state.user = res.user;
    state.categories = res.categories;
    setState({ demo: true }, "auth");
    await hydrate();
    gate.hidden = true;
    showApp();
    toast("پیش‌نمایش محلی فعال شد (ورود تلگرام نیست).", "ok", { duration: 3600 });
  } catch (err) {
    btn.disabled = false;
    btn.textContent = "پیش‌نمایش روی این کامپیوتر";
    toast(err?.message || "پیش‌نمایش محلی ممکن نیست.", "error");
  }
}

function showApp() {
  boot.hidden = true;
  gate.hidden = true;
  app.hidden = false;
  document.getElementById("user-chip").textContent = state.user?.display_name || "";
  document.getElementById("app").dataset.demo = String(Boolean(state.demo));
  if (state.demo) {
    const chip = document.getElementById("user-chip");
    chip.textContent = (state.user?.display_name || "") + " · نمایش محلی";
  }
  renderView(state.view);
}

// ------------------------------------------------------------------- routing
function renderView(name) {
  const target = views[name] || views.dashboard;
  for (const [key, view] of Object.entries(views)) {
    view.el.hidden = key !== name;
  }
  document.querySelectorAll(".tab[data-nav]").forEach((t) => {
    if (t.dataset.nav === name) t.setAttribute("aria-current", "page");
    else t.removeAttribute("aria-current");
  });
  state.view = name;
  window.scrollTo({ top: 0, behavior: "instant" in window ? "instant" : "auto" });
  target.el.replaceChildren();
  target.render(target.el);
  try { window.Telegram?.WebApp?.HapticFeedback?.selectionChanged?.(); } catch { /* ignore */ }
}

function bindNav() {
  document.querySelectorAll(".tab[data-nav]").forEach((tab) => {
    tab.addEventListener("click", () => {
      if (state.view === tab.dataset.nav) return;
      setState({ view: tab.dataset.nav }, "nav");
      renderView(tab.dataset.nav);
    });
  });
  const add = document.getElementById("nav-add");
  add.addEventListener("click", () => openQuickAdd());

  document.getElementById("theme-toggle").addEventListener("click", () => {
    const next = toggleTheme();
    const btn = document.getElementById("theme-toggle");
    btn.querySelector("use").setAttribute("href", next === "dark" ? "#i-moon" : "#i-sun");
    syncThemeRemote(next);
  });

  document.addEventListener("keydown", (e) => {
    if (e.defaultPrevented) return;
    const tag = (document.activeElement?.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") return;
    if (e.key.toLowerCase() === "n" && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      openQuickAdd();
    }
  });
}

async function syncThemeRemote(theme) {
  try {
    const res = await api("/settings", { method: "PUT", body: { theme } });
    setState({ user: res.user }, "user");
  } catch { /* local only */ }
}

// ------------------------------------------------------------- state events
// A dead tunnel URL cannot heal by itself: after a reconnect the mini app lives
// at a NEW address, so this already-loaded page is stranded. If retries keep
// failing, say it plainly instead of spinning the "offline" pill forever.
let offlineStrikes = 0;
const OFFLINE_STOP = 3;
window.addEventListener("taraz:offline", () => {
  offlineStrikes += 1;
  if (offlineStrikes < OFFLINE_STOP) return;
  showGate(
    "ارتباط با سرور قطع شد",
    "اتصال تونل عوض شده است. مینی‌اپ را ببندید و از دکمهٔ ربات دوباره باز کنید.",
    { retry: true }
  );
});

subscribe((reason) => {
  if (reason === "online") offlineStrikes = 0;
  if (!state.user) return;
  if (reason === "month" || reason === "demo-toggle") {
    const active = views[state.view];
    if (active && state.view !== "settings") {
      active.el.replaceChildren();
      active.render(active.el);
    }
  }
  if (reason === "offline") {
    const pill = document.getElementById("conn-pill");
    pill.hidden = false;
    pill.dataset.state = "offline";
    pill.textContent = "آفلاین";
  }
  if (reason === "online") {
    const pill = document.getElementById("conn-pill");
    pill.dataset.state = "ok";
    pill.textContent = "آنلاین";
    setTimeout(() => { pill.hidden = true; }, 1600);
  }
});

onAuthError(() => {
  // Session expired/tampered: do not pretend to save anything.
  showGate("نشست منقضی شد", "مینی‌اپ را ببندید و از دکمهٔ ربات دوباره باز کنید.", { retry: false });
});

window.addEventListener("taraz:auth-expired", () => {
  clearToken();
  showGate("نشست منقضی شد", "لطفاً مینی‌اپ را ببندید و دوباره باز کنید.", { retry: false });
});

// Telegram lifecycle: reopening refreshes auth (new initData → new session).
document.addEventListener("visibilitychange", async () => {
  if (document.visibilityState === "visible" && state.user && telegram?.initData) {
    try {
      const res = await api("/auth", { method: "POST", body: { init_data: telegram.initData } });
      saveToken(res.token);
      state.user = res.user;
      state.categories = res.categories;
    } catch { /* keep existing session */ }
  }
});

bindNav();
document.getElementById("theme-toggle").querySelector("use").setAttribute(
  "href", getPreference() === "dark" ? "#i-moon" : "#i-sun"
);
bootApp().catch((err) => {
  console.error(err);
  showGate("خطای غیرمنتظره", "بارگذاری برنامه با خطا مواجه شد. صفحه را دوباره باز کنید.", { retry: true });
});
