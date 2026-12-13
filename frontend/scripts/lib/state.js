// Central app state with a tiny pub/sub. No framework needed for this scale.
import { todayJalali, ymString } from "./jalali.js";

const listeners = new Set();

export const state = {
  token: null,
  demo: false,
  user: null,
  categories: [],
  today: null,           // [jy, jm, jd]
  todayStr: "",
  view: "dashboard",
  month: null,           // "YYYY-MM"
  includeDemo: true,
  theme: "system",
  saving: 0,
  online: navigator.onLine,
  limits: { amount_max_rials: 100_000_000_000_000, note_max: 300, colors: [], icons: [] },
};

export function initDates() {
  state.today = todayJalali();
  state.todayStr = `${state.today[0]}-${String(state.today[1]).padStart(2, "0")}-${String(state.today[2]).padStart(2, "0")}`;
  if (!state.month) state.month = ymString(state.today[0], state.today[1]);
}

export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function emit(reason = "") {
  for (const fn of listeners) {
    try { fn(reason); } catch (err) { console.error("state listener error", err); }
  }
}

export function setState(patch, reason = "") {
  Object.assign(state, patch);
  emit(reason);
}

export function categoryById(id) {
  return state.categories.find((c) => c.id === id) || null;
}

export function activeCategories(type) {
  return state.categories.filter((c) => c.type === type && !c.archived);
}

export function currency() {
  return state.user?.currency || "toman";
}

export function todayYmd() {
  return state.todayStr;
}

export function lastUsedCategory(type) {
  const col = type === "income" ? "last_income_category_id" : "last_expense_category_id";
  const id = state.user?.[col];
  const found = id ? state.categories.find((c) => c.id === id && c.type === type && !c.archived) : null;
  if (found) return found;
  return activeCategories(type).sort((a, b) => (b.is_default - a.is_default) || (a.sort_order - b.sort_order))[0] || null;
}
