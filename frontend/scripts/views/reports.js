import { h, icon, s } from "../lib/dom.js";
import { api } from "../lib/api.js";
import { state, setState } from "../lib/state.js";
import { money, toFa, monthLabel, pct } from "../lib/fmt.js";
import { monthNav } from "./dashboard.js";
import { resetTxFilters } from "./transactions.js";

let requestId = 0;
let lastRoot = null;

window.addEventListener("taraz:saved", () => {
  if (state.view === "reports" && lastRoot) {
    requestId += 1;
    lastRoot.replaceChildren();
    renderReports(lastRoot);
  }
});

export async function renderReports(root) {
  lastRoot = root;
  const my = ++requestId;
  const cur = state.user?.currency || "toman";
  if (!root.childElementCount) {
    root.replaceChildren(
      h("div", { class: "skel", style: "height:96px;margin-bottom:16px" }),
      h("div", { class: "skel", style: "height:220px;margin-bottom:16px" }),
      h("div", { class: "skel skel-row" }),
      h("div", { class: "skel skel-row" }));
  }

  let rep;
  try {
    rep = await api(`/reports?month=${state.month}&include_demo=${state.includeDemo ? 1 : 0}`);
  } catch (err) {
    if (my !== requestId) return;
    root.replaceChildren(h("div", { class: "empty" },
      h("div", { class: "em-ico" }, icon("alert", 26)),
      h("h3", {}, "گزارش دریافت نشد"),
      h("p", {}, err?.message || "دوباره تلاش کنید."),
      h("button", { type: "button", class: "btn btn-primary", onclick: () => { root.replaceChildren(); renderReports(root); } }, icon("refresh", 18), "تلاش دوباره")));
    return;
  }
  if (my !== requestId) return;

  const expenses = rep.categories.filter((c) => c.type === "expense");
  const demoOn = rep.demo_count > 0;

  const demoBanner = demoOn
    ? h("div", { class: "banner banner-warn" },
        icon("flask", 18),
        h("span", {}, `داده آزمایشی در این ماه: ${toFa(rep.demo_count)} از ${toFa(rep.tx_count)} تراکنش. اعداد شامل آن‌هاست.`),
        h("button", {
          type: "button", class: "btn btn-ghost",
          onclick: () => setState({ includeDemo: false }, "demo-toggle"),
        }, "حذف از گزارش"))
    : rep.demo_available > 0 && !state.includeDemo
      ? h("div", { class: "banner banner-info" },
          icon("info", 18),
          h("span", {}, "داده آزمایشی شما در این گزارش لحاظ نشده است."),
          h("button", {
            type: "button", class: "btn btn-secondary",
            onclick: () => setState({ includeDemo: true }, "demo-toggle"),
          }, "نمایش با نمونه"))
      : null;

  const hero = h("section", { class: "card report-hero", "aria-label": "خلاصه گزارش" },
    h("div", { class: "rh-grid" },
      h("div", { class: "rh-cell" }, h("small", {}, "درآمد"), h("strong", { class: "inc" }, money(rep.income_rials, cur))),
      h("div", { class: "rh-cell" }, h("small", {}, "هزینه"), h("strong", { class: "exp" }, money(rep.expense_rials, cur))),
      h("div", { class: "rh-cell net" },
        h("small", {}, "خالص ماه (درآمد − هزینه)"),
        h("strong", {}, money(rep.net_rials, cur))),
      h("div", { class: "rh-cell" }, h("small", {}, "تعداد تراکنش"), h("strong", {}, toFa(rep.tx_count))),
      h("div", { class: "rh-cell" },
        h("small", {}, `مقایسه با ${monthLabel(rep.previous.month)}`),
        deltaBlock(rep.expense_rials, rep.previous.expense_rials, cur, "هزینه"),
        deltaBlock(rep.income_rials, rep.previous.income_rials, cur, "درآمد")),
      h("div", { class: "rh-cell" },
        h("small", {}, "داده آزمایشی این ماه"),
        h("strong", {}, rep.demo_count > 0 ? `${toFa(rep.demo_count)} تراکنش نمونه` : "ندارد"),
        rep.demo_available > 0
          ? h("div", { style: "margin-top:5px;font-size:11px;color:var(--text-3)" }, `کل نمونه‌های حساب: ${toFa(rep.demo_available)}`)
          : null))
  );

  const emptyState = rep.tx_count === 0
    ? h("div", { class: "empty" },
        h("div", { class: "em-ico" }, icon("chart", 26)),
        h("h3", {}, "در این ماه داده‌ای نیست"),
        h("p", {}, "گزارش‌ها با ثبت اولین تراکنش ساخته می‌شوند. برای دیدن گزارش چند ماهه، از تنظیمات «داده آزمایشی» بسازید."),
        h("button", {
          type: "button", class: "btn btn-primary",
          onclick: () => setState({ view: "settings" }, "nav"),
        }, icon("flask", 18), "رفتن به ساخت داده آزمایشی"))
    : null;

  const catChart = expenses.length ? categoryChart(expenses, rep.expense_rials, cur) : null;
  const dayChart = rep.tx_count ? dailyChart(rep.daily, rep.days_in_month, cur) : null;

  const drill = expenses.length
    ? h("button", {
        type: "button", class: "btn btn-ghost btn-block",
        onclick: () => {
          resetTxFilters();
          setState({ view: "transactions", includeDemo: state.includeDemo }, "nav");
        },
      }, icon("list", 18), "دیدن تراکنش‌های این ماه")
    : null;

  root.replaceChildren(
    monthNav((month) => setState({ month }, "month")),
    demoBanner || "",
    hero,
    emptyState || "",
    catChart || "",
    dayChart || "",
    drill || ""
  );
}

function deltaBlock(current, previous, cur, label) {
  if (!previous) {
    return h("div", { style: "margin-top:6px" },
      h("span", { class: "delta flat" }, `${label}: ماه قبل داده‌ای ندارد`));
  }
  const diff = current - previous;
  const ratio = previous ? Math.round((diff / previous) * 100) : 0;
  const cls = diff > 0 ? "up" : diff < 0 ? "down" : "flat";
  const arrow = diff > 0 ? "▲" : diff < 0 ? "▼" : "•";
  return h("div", { style: "margin-top:6px" },
    h("span", { class: `delta ${cls}` },
      `${arrow} ${toFa(Math.abs(ratio))}٪ `,
      h("span", { style: "color:var(--text-3);font-weight:400" },
        `(${money(Math.abs(diff), cur, false)} ${label === "هزینه" ? (diff > 0 ? "بیشتر" : "کمتر") : (diff > 0 ? "بیشتر" : "کمتر")})`)));
}

function categoryChart(categories, totalExpense, cur) {
  const worst = categories.reduce((max, c) => (c.total_rials > max ? c.total_rials : max), 0);
  const rows = categories.map((c) => {
    const share = pct(c.total_rials, totalExpense);
    const width = pct(c.total_rials, worst);
    return h("div", { class: "hbar-row", title: `${c.name}: ${money(c.total_rials, cur)}` },
      h("div", { class: "hbar-name" },
        h("i", { style: `background:${c.color}` }),
        h("span", {}, c.name)),
      h("div", { class: "hbar-track", role: "img", "aria-label": `${c.name}: ${money(c.total_rials, cur)}، ${toFa(share)} درصد از هزینه` },
        h("div", { class: "hbar-fill", style: `width:${width}%;background:${c.color}` })),
      h("div", { class: "hbar-val" }, money(c.total_rials, cur, false),
        h("span", { class: "hbar-pct" }, `${toFa(share)}٪`)));
  });

  const legendParts = categories.map((c) =>
    h("span", { class: "lg" }, h("i", { style: `background:${c.color}` }),
      h("span", {}, c.name, " "), h("b", {}, money(c.total_rials, cur, false))));

  return h("section", { class: "card chart-card", "aria-label": "هزینه به تفکیک دسته" },
    h("h2", { class: "chart-title" }, "هزینه به تفکیک دسته"),
    h("p", { class: "chart-sub" }, `جمع هزینه این ماه: ${money(totalExpense, cur)} — گزارش دقیقاً با فهرست تراکنش‌ها هم‌خوان است.`),
    h("div", { class: "hbar" }, rows),
    h("div", { class: "legend" }, legendParts));
}

function dailyChart(daily, daysInMonth, cur) {
  const W = 340, H = 150, PAD = 8;
  const maxValue = daily.reduce((m, d) => Math.max(m, d.expense, d.income), 0) || 1;
  const step = (W - PAD * 2) / daysInMonth;
  const barW = Math.max(2.5, step * 0.34);

  const gridLines = [0.25, 0.5, 0.75, 1].map((f) =>
    s("line", { x1: PAD, x2: W - PAD, y1: H - 18 - (H - 30) * f, y2: H - 18 - (H - 30) * f, class: "grid-line" }));

  const bars = [];
  const points = [];
  const baseY = H - 18;
  for (const d of daily) {
    const x0 = W - PAD - d.day * step; // RTL: day 1 on the right
    const cx = x0 - step / 2;
    const expH = ((H - 30) * d.expense) / maxValue;
    const incH = ((H - 30) * d.income) / maxValue;
    if (d.expense) bars.push(s("rect", { x: x0 + step * 0.08, y: baseY - expH, width: barW, height: Math.max(expH, 1.5), rx: 1.6, class: "bar-exp" }));
    if (d.income) bars.push(s("rect", { x: x0 + step * 0.08 + barW + 1, y: baseY - incH, width: barW, height: Math.max(incH, 1.5), rx: 1.6, class: "bar-inc" }));
    points.push([cx, baseY - expH]);
  }
  // Area under the expense line for the "quiet" days; dots for active days.
  const areaPath = "M " + points.map(([x, y], i) => `${i === 0 ? "" : "L "}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ")
    + ` L ${points[points.length - 1][0].toFixed(1)} ${baseY} L ${points[0][0].toFixed(1)} ${baseY} Z`;
  const dots = daily.filter((d) => d.expense).map((d) => {
    const x0 = W - PAD - d.day * step;
    const expH = ((H - 30) * d.expense) / maxValue;
    return s("circle", { cx: x0 - step / 2, cy: baseY - expH, r: 2.4, class: "day-dot" });
  });
  const todayMark = (() => {
    const t = state.today;
    if (state.month !== `${t[0]}-${String(t[1]).padStart(2, "0")}`) return [];
    const x = W - PAD - (t[2] - 0.5) * step;
    return [s("line", { x1: x, x2: x, y1: 6, y2: baseY, class: "day-bar-today" })];
  })();
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, class: "day-chart", role: "img",
    "aria-label": `نمودار روزانه هزینه و درآمد ${toFa(daysInMonth)} روز ماه` },
    ...gridLines, s("line", { x1: PAD, x2: W - PAD, y1: baseY, y2: baseY, class: "grid-line" }),
    s("path", { d: areaPath, class: "day-area" }),
    ...todayMark, ...dots, ...bars);

  const totalExp = daily.reduce((a, d) => a + d.expense, 0);
  const totalInc = daily.reduce((a, d) => a + d.income, 0);
  const busiest = daily.reduce((best, d) => (d.expense > (best?.expense || 0) ? d : best), null);

  return h("section", { class: "card chart-card", "aria-label": "جریان روزانه" },
    h("h2", { class: "chart-title" }, "جریان روزانه ماه"),
    h("p", { class: "chart-sub" }, busyiestText(busiest, cur)),
    svg,
    h("div", { class: "chart-axis" },
      h("span", {}, `روز ${toFa(daysInMonth)}`),
      h("span", {}, "روز ۱"),
    ),
    h("div", { class: "legend" },
      h("span", { class: "lg" }, h("i", { style: "background:var(--expense)" }), "هزینه ", h("b", {}, money(totalExp, cur, false))),
      h("span", { class: "lg" }, h("i", { style: "background:var(--income)" }), "درآمد ", h("b", {}, money(totalInc, cur, false))))
  );
}

function busyiestText(busiest, cur) {
  if (!busiest || !busiest.expense) return "در این ماه هزینه‌ای ثبت نشده است.";
  return `بیشترین هزینه در روز ${toFa(busiest.day)} ماه: ${money(busiest.expense, cur)}`;
}
