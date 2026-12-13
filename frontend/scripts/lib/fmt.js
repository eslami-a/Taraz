// Persian formatting helpers shared by all views.
const FA_DIGITS = "۰۱۲۳۴۵۶۷۸۹";
const AR_DIGITS = "٠١٢٣٤٥٦٧٨٩";

export const MONTHS = [
  "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
  "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
];
export const WEEKDAYS = ["شنبه", "یک‌شنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنج‌شنبه", "جمعه"];
export const WEEKDAYS_SHORT = ["ش", "ی", "د", "س", "چ", "پ", "ج"];

export function toFa(value) {
  return String(value).replace(/[0-9]/g, (d) => FA_DIGITS[+d]);
}

export function toLatin(value) {
  return String(value)
    .replace(/[۰-۹]/g, (d) => String(FA_DIGITS.indexOf(d)))
    .replace(/[٠-٩]/g, (d) => String(AR_DIGITS.indexOf(d)));
}

export function groupFa(n) {
  const s = String(Math.trunc(Math.abs(n)));
  const grouped = s.replace(/\B(?=(\d{3})+(?!\d))/g, "٬");
  return (n < 0 ? "−" : "") + toFa(grouped).replace(/-/g, "−");
}

/** Format rials for display in the user's currency (exact, never rounds). */
export function money(rials, currency, withLabel = true) {
  const v = Math.round(Number(rials) || 0);
  let text;
  if (currency === "rial") {
    text = groupFa(Math.abs(v));
  } else {
    const whole = Math.trunc(Math.abs(v) / 10);
    const tenth = Math.abs(v) % 10;
    text = groupFa(whole) + (tenth ? "٫" + toFa(tenth) : "");
  }
  const signed = v < 0 ? "−" + text : text;
  return withLabel ? signed + " " + (currency === "rial" ? "ریال" : "تومان") : signed;
}

export function unitLabel(currency) {
  return currency === "rial" ? "ریال" : "تومان";
}

/**
 * Parse user input in the current display currency → integer rials.
 * Integer input only, except when `allowTenth` is set (editing a stored value
 * whose rial amount is not divisible by 10 in toman mode) where one decimal
 * digit is accepted and preserved exactly.
 */
export function parseAmountToRials(raw, currency, { allowTenth = false } = {}) {
  const normalized = toLatin(raw).replace(/[٬,\s\u200c\u200f\u200e\u00a0]/g, "");
  let tenth = 0;
  let cleaned = normalized;
  if (currency === "toman" && allowTenth) {
    const m = /^(\d+)(?:[٫.](\d))?$/.exec(normalized);
    if (m) {
      cleaned = m[1];
      tenth = m[2] ? Number(m[2]) : 0;
    }
  }
  if (!cleaned) return { ok: false, error: "مبلغ را وارد کنید." };
  if (!/^[0-9]+$/.test(cleaned)) return { ok: false, error: "فقط رقم وارد کنید (بدون حرف یا علامت)." };
  if (cleaned.length > 15) return { ok: false, error: "مبلغ بیش از حد بزرگ است." };
  const units = parseInt(cleaned, 10);
  if (!Number.isSafeInteger(units) || units <= 0) return { ok: false, error: "مبلغ باید بزرگ‌تر از صفر باشد." };
  const rials = currency === "rial" ? units : units * 10 + tenth;
  if (rials > 100_000_000_000_000) return { ok: false, error: "مبلغ بیش از حد بزرگ است." };
  return { ok: true, rials, units };
}

/** Split a rial value into editable whole units in the display currency. */
export function rialsToInput(rials, currency) {
  if (currency === "rial") return String(rials);
  const whole = Math.trunc(rials / 10);
  const tenth = rials % 10;
  return tenth ? `${whole}.${tenth}` : String(whole);
}

export function faDate(ymd) {
  if (!ymd || ymd.length < 10) return "";
  const y = ymd.slice(0, 4), m = +ymd.slice(5, 7), d = +ymd.slice(8, 10);
  return `${toFa(d)} ${MONTHS[m - 1]} ${toFa(y)}`;
}

export function faDateShort(ymd) {
  if (!ymd || ymd.length < 10) return "";
  const m = +ymd.slice(5, 7), d = +ymd.slice(8, 10);
  return `${toFa(d)} ${MONTHS[m - 1]}`;
}

export function monthLabel(ym) {
  const y = ym.slice(0, 4), m = +ym.slice(5, 7);
  return `${MONTHS[m - 1]} ${toFa(y)}`;
}

export function clampText(text, n) {
  const s = String(text ?? "");
  return s.length > n ? s.slice(0, n - 1) + "…" : s;
}

export function pct(part, whole) {
  if (!whole) return 0;
  return Math.max(0, Math.min(100, Math.round((part / whole) * 100)));
}

// ---------------------------------------------------------------- amount words
// «معادل حرفی» — how Iranians actually say money: 500000 → «۵۰۰ هزار تومان».
// Only scale words are used (هزار / میلیون / میلیارد / هزار میلیارد); the small
// leading part stays numeric (۲۵۰ هزار) because «دویست و پنجاه هزار» is slower to
// read than the digits. Exact toman tenths are preserved (۱۲۳٬۴۵۶٫۷ تومان).
const _SCALES = [
  { div: 1e9, word: "میلیارد" },
  { div: 1e6, word: "میلیون" },
  { div: 1e3, word: "هزار" },
];

/**
 * Persian reading of a rial amount in the display currency.
 * withLabel=false omits the unit (used where the unit is already on screen).
 * Returns null for zero/negative/non-finite input.
 */
export function amountInWords(rials, currency, withLabel = true) {
  const v = Math.round(Number(rials) || 0);
  if (!Number.isFinite(v) || v <= 0) return null;
  const unit = currency === "rial" ? "ریال" : "تومان";

  let whole = currency === "rial" ? v : Math.trunc(v / 10);
  const tenth = currency === "rial" ? 0 : v % 10;
  if (whole <= 0 && !tenth) return null;

  const parts = [];
  const trillions = Math.floor(whole / 1e12);
  if (trillions > 0) {
    parts.push(`${groupFa(trillions)} هزار میلیارد`);
    whole -= trillions * 1e12;
  }
  for (const { div, word } of _SCALES) {
    if (whole >= div) {
      const q = Math.floor(whole / div);
      // «۱ هزار و ۵۰۰» reads worse than «۱٬۵۰۰»; below 10k keep plain digits.
      if (div === 1e3 && whole < 10_000 && parts.length === 0) break;
      parts.push(`${groupFa(q)} ${word}`);
      whole -= q * div;
    }
  }
  if (whole > 0) {
    parts.push(tenth ? `${groupFa(whole)}٫${toFa(tenth)}` : groupFa(whole));
  } else if (tenth && parts.length) {
    parts[parts.length - 1] = `${parts[parts.length - 1]}٫${toFa(tenth)}`;
  }
  if (!parts.length) return null;

  const words = parts.length === 1 ? parts[0] : `${parts.join(" و ")}`;
  return withLabel ? `${words} ${unit}` : words;
}
