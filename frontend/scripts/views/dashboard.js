import { h, icon } from "../lib/dom.js";
import { api } from "../lib/api.js";
import { state, setState } from "../lib/state.js";
import { money, monthLabel, toFa } from "../lib/fmt.js";
import { addMonths, ymString } from "../lib/jalali.js";
import { openQuickAdd } from "../ui/quickadd.js";
import { txRow, renderTxGrouped } from "./txrow.js";

let requestId = 0;
let lastRoot = null;

// Re-render the dashboard without a skeleton flash (used after saves/deletes).
export function refreshDashboard() {
  if (!lastRoot) return;
  requestId += 1;  // invalidate in-flight requests
  renderDashboard(lastRoot, { silent: true });
}

window.addEventListener("taraz:saved", () => {
  if (state.view === "dashboard") refreshDashboard();
});

export function monthNav(onChange) {
  const y = +state.month.slice(0, 4);
  const m = +state.month.slice(5, 7);
  const prev = addMonths(y, m, -1);
  const next = addMonths(y, m, 1);
  const curYm = ymString(state.today[0], state.today[1]);
  const isCurrent = curYm === state.month;
  const future = (next[0] * 12 + next[1]) > (state.today[0] * 12 + state.today[1]);

  const nav = h(
    "nav",
    { class: "month-nav", "aria-label": "انتخاب ماه" },
    h("button", {
      type: "button", "aria-label": "ماه بعد",
      onclick: () => onChange(ymString(next[0], next[1])),
    }, icon("chevron-left", 20)),
    h("div", { class: "month-label" },
      h("span", {}, monthLabel(state.month)),
      h("small", {}, isCurrent ? "ماه جاری" : future ? "ماه آینده" : "")),
    h("button", {
      type: "button", "aria-label": "ماه قبل",
      onclick: () => onChange(ymString(prev[0], prev[1])),
    }, icon("chevron-right", 20))
  );
  if (!isCurrent) {
    nav.insertBefore(
      h("button", { type: "button", class: "today-btn", onclick: () => onChange(curYm) }, "ماه جاری"),
      nav.children[1]
    );
  }
  return nav;
}

export async function renderDashboard(root, { silent = false } = {}) {
  const my = ++requestId;
  const firstLoad = root.childElementCount === 0;
  const cur = state.user?.currency || "toman";
  lastRoot = root;
  const keep = silent && !root.dataset.memo;

  if (firstLoad && !keep) {
    root.replaceChildren(
      h("div", { class: "cards" },
        h("div", { class: "skel skel-card" }),
        h("div", { class: "skel skel-card" }),
        h("div", { class: "skel skel-card" })),
      h("div", { class: "skel", style: "height:84px;margin-bottom:20px" }),
      h("div", { class: "skel skel-row" }),
      h("div", { class: "skel skel-row" }),
      h("div", { class: "skel skel-row" })
    );
  }

  let data;
  try {
    data = await api(`/dashboard?month=${state.month}&include_demo=${state.includeDemo ? 1 : 0}`);
  } catch (err) {
    if (my !== requestId) return;
    renderError(root, err);
    return;
  }
  if (my !== requestId) return;

  const s = data.summary;
  const demoActive = data.demo.count > 0;

  let demoBanner = null;
  if (demoActive && s.demo_count > 0 && !state.includeDemo) {
    demoBanner = h("div", { class: "banner banner-info" },
      icon("info", 18),
      h("span", {}, `داده‌های آزمایشی فعال است، اما در این نمایش لحاظ نشده (${toFa(s.demo_count)} رکورد کنار گذاشته شد).`),
      h("button", {
        type: "button", class: "btn btn-secondary",
        onclick: () => setState({ includeDemo: true }, "demo-toggle"),
      }, "نمایش با داده آزمایشی"));
  } else if (demoActive && s.demo_count > 0) {
    demoBanner = h("div", { class: "banner banner-warn" },
      icon("flask", 18),
      h("span", {}, `این ماه شامل ${toFa(s.demo_count)} تراکنش آزمایشی است؛ اعداد شامل آن‌هاست.`),
      h("button", {
        type: "button", class: "btn btn-ghost",
        onclick: () => setState({ includeDemo: false }, "demo-toggle"),
      }, "بدون داده آزمایشی"));
  }

  const summaryCards = h("section", { class: "cards", "aria-label": "خلاصه ماه" },
    sumCard("درآمد ماه", money(s.income_rials, cur), "inc", icon("wallet", 16)),
    sumCard("هزینه ماه", money(s.expense_rials, cur), "exp", icon("basket", 16)),
    h("div", { class: "card card-sum card-net" },
      h("div", { class: "lbl" }, icon("chart", 16), "خالص ماه"),
      h("div", { class: "val" }, money(s.net_rials, cur)),
      h("div", { class: "sub" }, "درآمد منهای هزینه"))
  );

  const hero = h("button", { type: "button", class: "hero-add", "aria-label": "ثبت تراکنش جدید" },
    h("span", { class: "plus-bubble" }, icon("plus", 26)),
    h("span", { class: "ha-text" },
      h("strong", {}, "ثبت تراکنش"),
      h("span", {}, "مبلغ را بنویسید، ثبت کنید — همین")),
    h("kbd", {}, "N")
  );
  hero.addEventListener("click", () => openQuickAdd());

  const recent = h("section", { class: "section", "aria-label": "تراکنش‌های اخیر" },
    h("div", { class: "section-head" },
      h("h2", { class: "section-title" }, "تراکنش‌های اخیر"),
      h("button", {
        type: "button", class: "section-link",
        onclick: () => setState({ view: "transactions" }, "nav"),
      }, "همه تراکنش‌ها")),
    data.recent.length
      ? h("div", { class: "tx-list" }, data.recent.map((t) =>
          txRow(t, cur, { onChange: () => renderDashboard(root) })))
      : h("div", { class: "empty" },
          h("div", { class: "em-ico" }, icon("sparkle", 26)),
          h("h3", {}, s.tx_count ? "تراکنشی برای نمایش نیست" : "هنوز تراکنشی ثبت نشده"),
          h("p", {}, s.tx_count
            ? "در این ماه تراکنشی ثبت نشده است. ماه دیگری را ببینید."
            : "اولین هزینهٔ امروز را در چند ثانیه ثبت کنید؛ همه‌چیز همین‌جا خلاصه می‌شود."),
          h("button", { type: "button", class: "btn btn-primary", onclick: () => openQuickAdd() }, icon("plus", 18), s.tx_count ? "ثبت تراکنش" : "ثبت اولین تراکنش"))
  );

  const insight = h("div", { class: "banner banner-info" },
    icon("sparkles", 18),
    h("span", {}, "تحلیل هوشمند در نسخه‌های آینده و فقط با خواست صریح شما فعال می‌شود؛ در نسخهٔ فعلی هیچ داده‌ای به سرویس بیرونی نمی‌رود.")
  );

  root.replaceChildren(monthNav((month) => setState({ month }, "month")), demoBanner || "", summaryCards, hero, recent, insight);
  root.dataset.memo = "1";
}

function sumCard(label, value, kind, ic) {
  return h("div", { class: "card card-sum" },
    h("div", { class: "lbl" }, ic, label),
    h("div", { class: `val val-${kind}` }, value),
    h("div", { class: "sub" }, kind === "inc" ? "جمع درآمدهای ماه" : "جمع هزینه‌های ماه"));
}

function renderError(root, err) {
  root.replaceChildren(
    h("div", { class: "empty" },
      h("div", { class: "em-ico" }, icon("alert", 26)),
      h("h3", {}, "بارگذاری ناموفق بود"),
      h("p", {}, err?.message || "اتصال به سرور برقرار نشد."),
      h("button", { type: "button", class: "btn btn-primary", onclick: () => { root.replaceChildren(); renderDashboard(root); } }, icon("refresh", 18), "تلاش دوباره"))
  );
}

export { renderTxGrouped };
