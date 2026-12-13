// Theme system: `system` (follows Telegram / OS), `light`, `dark`.
// Persisted server-side per user (settings) and in localStorage for instant
// application before /me loads. The iframe preview always defaults to light.
const KEY = "taraz.theme";
const mq = window.matchMedia("(prefers-color-scheme: dark)");

export function getPreference() {
  try { return localStorage.getItem(KEY) || "system"; } catch { return "system"; }
}

export function setThemePreference(value) {
  try { localStorage.setItem(KEY, value); } catch { /* ignore */ }
}

function effective(pref) {
  if (pref === "light" || pref === "dark") return pref;
  // Telegram provides colorScheme; fall back to CSS media query.
  const scheme = window.Telegram?.WebApp?.colorScheme;
  if (scheme === "dark" || scheme === "light") return scheme;
  return mq.matches ? "dark" : "light";
}

export function applyTheme(pref = getPreference()) {
  const theme = effective(pref);
  document.documentElement.dataset.theme = theme;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", theme === "dark" ? "#121816" : "#f4f1ea");
  try {
    const wa = window.Telegram?.WebApp;
    if (wa) {
      wa.setHeaderColor?.(theme === "dark" ? "#121816" : "#f4f1ea");
      wa.setBackgroundColor?.(theme === "dark" ? "#121816" : "#f4f1ea");
    }
  } catch { /* older clients */ }
  document.dispatchEvent(new CustomEvent("taraz:theme", { detail: { theme, pref } }));
  return theme;
}

export function initTheme() {
  applyTheme(getPreference());
  mq.addEventListener?.("change", () => { if (getPreference() === "system") applyTheme("system"); });
}

export function toggleTheme() {
  const current = getPreference();
  const nextEff = effective(current) === "dark" ? "light" : "dark";
  setThemePreference(nextEff);
  applyTheme(nextEff);
  return nextEff;
}
