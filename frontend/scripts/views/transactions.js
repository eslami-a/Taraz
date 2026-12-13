import { h, icon } from "../lib/dom.js";
import { api } from "../lib/api.js";
import { state, setState } from "../lib/state.js";
import { money, toFa } from "../lib/fmt.js";
import { renderTxGrouped } from "./txrow.js";
import { monthNav } from "./dashboard.js";
import { openQuickAdd } from "../ui/quickadd.js";

const PAGE = 25;
let filters = { type: "", categoryId: "", q: "" };
let seq = 0;
let lastRoot = null;

export function refreshTransactions() {
  if (!lastRoot) return;
  seq += 1;
  lastRoot.replaceChildren();
  renderTransactions(lastRoot);
}

window.addEventListener("taraz:saved", () => {
  if (state.view === "transactions") refreshTransactions();
});

export function resetTxFilters() {
  filters = { type: "", categoryId: "", q: "" };
}

export async function renderTransactions(root) {
  lastRoot = root;
  const cur = state.user?.currency || "toman";
  const body = h("div", {});
  const count = h("div", { class: "result-count", "aria-live": "polite" });
  body.appendChild(count);

  const refresh = () => { body.replaceChildren(count); load(body, cur); };

  const searchInput = h("input", {
    class: "input",
    type: "search",
    placeholder: "جست‌وجو در یادداشت یا دسته…",
    "aria-label": "جست‌وجو در تراکنش‌ها",
    value: filters.q,
    enterkeyhint: "search",
  });
  let debounce = null;
  searchInput.addEventListener("input", () => {
    clearTimeout(debounce);
    debounce = setTimeout(() => { filters.q = searchInput.value.trim(); refresh(); }, 280);
  });

  const typeValues = ["", "expense", "income"];
  const typeLabels = ["همه", "هزینه", "درآمد"];
  const typeChips = typeValues.map((value, i) =>
    h("button", {
      type: "button", class: "fchip", "aria-pressed": String(filters.type === value),
    }, typeLabels[i]));
  typeChips.forEach((btn, i) => {
    btn.addEventListener("click", () => {
      filters.type = typeValues[i];
      typeChips.forEach((b, j) => b.setAttribute("aria-pressed", String(j === i)));
      refresh();
    });
  });

  const catSelect = h("select", { "aria-label": "فیلتر دسته" },
    h("option", { value: "" }, "همه دسته‌ها"),
    state.categories.map((c) =>
      h("option", { value: String(c.id), selected: String(c.id) === filters.categoryId },
        `${c.name} — ${c.type === "income" ? "درآمد" : "هزینه"}`)));
  catSelect.addEventListener("change", () => { filters.categoryId = catSelect.value; refresh(); });
  const catChip = h("span", { class: "select-chip" }, icon("chevron-down", 16), catSelect);

  const demoChip = h("button", {
    type: "button", class: "fchip", "aria-pressed": String(!state.includeDemo),
  }, "بدون داده آزمایشی");
  demoChip.addEventListener("click", () => {
    setState({ includeDemo: !state.includeDemo }, "demo-toggle");
    demoChip.setAttribute("aria-pressed", String(!state.includeDemo));
  });

  root.replaceChildren(
    monthNav((month) => setState({ month }, "month")),
    h("div", { class: "filter-bar" },
      h("div", { class: "search-box" }, icon("search", 19), searchInput),
      h("div", { class: "filter-chips" }, ...typeChips, demoChip),
      h("div", { class: "filter-chips" }, catChip)),
    body
  );
  await load(body, cur);
}

async function load(body, cur) {
  const my = ++seq;
  const count = body.querySelector(".result-count");
  if (count) count.textContent = "در حال بارگذاری…";

  const offset = 0;
  const collect = async (offsetValue) => {
    const params = new URLSearchParams({
      limit: String(PAGE),
      offset: String(offsetValue),
      include_demo: state.includeDemo ? "1" : "0",
    });
    if (state.month) params.set("month", state.month);
    if (filters.type) params.set("type", filters.type);
    if (filters.categoryId) params.set("category_id", filters.categoryId);
    if (filters.q) params.set("q", filters.q);
    return api(`/transactions?${params}`);
  };

  let data;
  try {
    data = await collect(offset);
  } catch (err) {
    if (my !== seq) return;
    if (count) count.textContent = "";
    body.querySelectorAll(".tx-list-wrap, .load-more-wrap, .empty").forEach((n) => n.remove());
    body.appendChild(h("div", { class: "empty" },
      h("div", { class: "em-ico" }, icon("alert", 26)),
      h("h3", {}, "دریافت تراکنش‌ها ناموفق بود"),
      h("p", {}, err?.message || "دوباره تلاش کنید."),
      h("button", {
        type: "button", class: "btn btn-primary",
        onclick: () => { body.replaceChildren(count); load(body, cur); },
      }, icon("refresh", 18), "تلاش دوباره")));
    return;
  }
  if (my !== seq) return;

  let items = data.items;
  const total = data.total;
  if (count) {
    count.textContent = total === 0
      ? "تراکنشی یافت نشد"
      : `${toFa(total)} تراکنش · هزینه ${money(data.summary.expense_rials, cur)} · درآمد ${money(data.summary.income_rials, cur)}`;
  }
  body.querySelectorAll(".tx-list-wrap, .load-more-wrap, .empty").forEach((n) => n.remove());

  if (total === 0) {
    body.appendChild(h("div", { class: "empty" },
      h("div", { class: "em-ico" }, icon("list", 26)),
      h("h3", {}, filters.q || filters.type || filters.categoryId ? "نتیجه‌ای پیدا نشد" : "این ماه تراکنشی ندارد"),
      h("p", {}, filters.q || filters.type || filters.categoryId
        ? "فیلترها یا عبارت جست‌وجو را تغییر دهید."
        : "همین حالا یک تراکنش ثبت کنید یا ماه دیگری را ببینید."),
      h("button", { type: "button", class: "btn btn-primary", onclick: () => openQuickAdd() }, icon("plus", 18), "ثبت تراکنش")));
    return;
  }

  const wrap = h("div", { class: "tx-list-wrap" });
  const renderList = () => {
    wrap.replaceChildren(renderTxGrouped(items, cur, {
      onChange: () => { body.replaceChildren(count); load(body, cur); },
    }));
  };
  renderList();
  body.appendChild(wrap);

  const moreWrap = h("div", { class: "load-more-wrap" });
  const showMore = () => {
    moreWrap.replaceChildren();
    if (items.length >= total) return;
    const more = h("button", { type: "button", class: "btn btn-ghost" }, "نمایش بیشتر");
    more.addEventListener("click", async () => {
      more.disabled = true;
      more.textContent = "در حال بارگذاری…";
      try {
        const nextData = await collect(items.length);
        if (my !== seq) return;
        items = items.concat(nextData.items);
        renderList();
        showMore();
      } catch {
        more.disabled = false;
        more.textContent = "نمایش بیشتر";
      }
    });
    moreWrap.appendChild(more);
  };
  showMore();
  body.appendChild(moreWrap);
}
