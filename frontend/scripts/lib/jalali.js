// Jalali calendar for the UI (mirror of app/lib/jalali.py).
// Borkowski integer algorithm; the server remains the source of truth for
// validation — this only drives pickers and labels.
export const MONTHS = ["فروردین","اردیبهشت","خرداد","تیر","مرداد","شهریور","مهر","آبان","آذر","دی","بهمن","اسفند"];

function div(a, b) { return a * b >= 0 ? Math.floor(a / b) : -Math.floor(-a / b); }

export function j2gRaw(jy, jm, jd) {
  const jy2 = jy + 1595;
  let days = -355668 + 365 * jy2 + div(jy2, 33) * 8 + div((jy2 % 33) + 3, 4)
    + jd + (jm - 1) * 31 - div(jm, 7) * (jm - 7);
  let gy = 400 * div(days, 146097);
  days %= 146097;
  if (days > 36524) {
    days -= 1;
    gy += 100 * div(days, 36524);
    days %= 36524;
    if (days >= 365) days += 1;
  }
  gy += 4 * div(days, 1461);
  days %= 1461;
  if (days > 365) {
    gy += div(days - 1, 365);
    days = (days - 1) % 365;
  }
  let gd = days + 1;
  const leap = (gy % 4 === 0 && gy % 100 !== 0) || gy % 400 === 0;
  const sal = [0, 31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  let gm = 1;
  while (gm <= 12) {
    if (gd <= sal[gm]) break;
    gd -= sal[gm];
    gm += 1;
  }
  return [gy, gm, gd];
}

export function g2j(gy, gm, gd) {
  const gdm = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334];
  const gy2 = gm > 2 ? gy + 1 : gy;
  let days = 355666 + 365 * gy + div(gy2 + 3, 4) - div(gy2 + 99, 100)
    + div(gy2 + 399, 400) + gd + gdm[gm - 1];
  let jy = -1595 + 33 * div(days, 12053);
  days %= 12053;
  jy += 4 * div(days, 1461);
  days %= 1461;
  if (days > 365) {
    jy += div(days - 1, 365);
    days = (days - 1) % 365;
  }
  let jm, jd;
  if (days < 186) {
    jm = 1 + div(days, 31);
    jd = 1 + (days % 31);
  } else {
    jm = 7 + div(days - 186, 30);
    jd = 1 + ((days - 186) % 30);
  }
  return [jy, jm, jd];
}

export function isLeap(jy) {
  const [gy, gm, gd] = j2gRaw(jy, 12, 30);
  const back = g2j(gy, gm, gd);
  return back[0] === jy && back[1] === 12 && back[2] === 30;
}

export function monthLength(jy, jm) {
  if (jm <= 6) return 31;
  if (jm <= 11) return 30;
  return isLeap(jy) ? 30 : 29;
}

export function todayJalali() {
  const now = new Date();
  return g2j(now.getFullYear(), now.getMonth() + 1, now.getDate());
}

export function ymString(jy, jm) {
  return `${String(jy).padStart(4, "0")}-${String(jm).padStart(2, "0")}`;
}

export function ymdString(jy, jm, jd) {
  return `${ymString(jy, jm)}-${String(jd).padStart(2, "0")}`;
}

export function parseYmd(s) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(s || "")) return null;
  const jy = +s.slice(0, 4), jm = +s.slice(5, 7), jd = +s.slice(8, 10);
  if (jm < 1 || jm > 12 || jd < 1 || jd > monthLength(jy, jm)) return null;
  return [jy, jm, jd];
}

export function addMonths(jy, jm, delta) {
  const total = jy * 12 + (jm - 1) + delta;
  const ny = Math.floor(total / 12);
  const nm = (total % 12 + 12) % 12 + 1;
  return [ny, nm];
}

/** 0 = Saturday … 6 = Friday for a Jalali date. */
export function weekdayIndex(jy, jm, jd) {
  const [gy, gm, gd] = j2gRaw(jy, jm, jd);
  const d = new Date(gy, gm - 1, gd);
  return (d.getDay() + 1) % 7;
}
