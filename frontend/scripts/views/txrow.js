// Transaction row + grouped list + detail/action sheet.
import { h, icon, clear } from "../lib/dom.js";
import { money, amountInWords, faDate, toFa, WEEKDAYS, MONTHS } from "../lib/fmt.js";
import { parseYmd, weekdayIndex } from "../lib/jalali.js";
import { openSheet } from "../ui/sheet.js";
import { confirmDialog } from "../ui/dialog.js";
import { toast } from "../ui/toast.js";
import { api } from "../lib/api.js";
import { openQuickAdd } from "../ui/quickadd.js";

export function txRow(t, currency, { clickable = true, onChange } = {}) {
  const cat = t.category || { name: "—", color: "#7E8B99", icon: "tag" };
  const isIncome = t.type === "income";
  const amount = money(t.amount_rials, currency, false);
  const title = t.note || cat.name;
  const meta = t.note ? cat.name : "";

  const el = h(
    clickable ? "button" : "div",
    {
      class: "tx-row",
      ...(clickable ? { type: "button", "aria-label": `${title}، ${amount}، ${faDate(t.tx_date)}` } : {}),
    },
    h("span", { class: "tx-icon", style: `--cat:${cat.color}` }, icon(cat.icon || "tag", 22)),
    h("span", { class: "tx-main" },
      h("span", { class: "tx-title" },
        h("span", { class: "tx-cat" }, title),
        t.is_demo ? h("span", { class: "demo-dot", title: "داده آزمایشی", "aria-label": "داده آزمایشی" }, "آ") : null),
      h("span", { class: "tx-meta" },
        meta ? `${meta} · ` : "",
        h("span", { class: "tx-date" }, faDate(t.tx_date)))),
    h("span", { class: `tx-amount ${isIncome ? "inc" : "exp"}` },
      `${isIncome ? "+" : "−"}${amount}`,
      h("small", {}, isIncome ? "درآمد" : "هزینه"))
  );
  if (clickable) {
    el.addEventListener("click", () => openTransactionDetail(t, onChange));
  }
  return el;
}

export function renderTxGrouped(items, currency, { onChange } = {}) {
  const wrap = h("div", { class: "tx-list" });
  let currentDate = null;
  for (const t of items) {
    if (t.tx_date !== currentDate) {
      currentDate = t.tx_date;
      wrap.appendChild(dayLabel(t.tx_date));
    }
    wrap.appendChild(txRow(t, currency, { onChange }));
  }
  return wrap;
}

export function dayLabel(ymd) {
  const parsed = parseYmd(ymd);
  let text = faDate(ymd);
  if (parsed) {
    const wd = WEEKDAYS[weekdayIndex(...parsed)];
    text = `${wd}، ${faDate(ymd)}`;
    if (ymd === undefined) text = faDate(ymd);
  }
  return h("div", { class: "tx-day-label" }, text);
}

export async function openTransactionDetail(t, onChange) {
  const currency = (await import("../lib/state.js")).state.user?.currency || "toman";
  const isIncome = t.type === "income";
  const sheet = openSheet({ title: "جزئیات تراکنش", labelledBy: "txn-detail-title" });
  sheet.el.querySelector(".sheet-title").id = "txn-detail-title";

  const cat = t.category || { name: "—", color: "#7E8B99", icon: "tag" };
  // The words reading only adds value for large amounts that are hard to parse
  // at a glance (millions+); «۲۵۰٬۰۰۰ تومان (۲۵۰ هزار تومان)» would be noise.
  const words = amountInWords(t.amount_rials, currency);
  const worthWords = words && /میلیون|میلیارد/.test(words);
  const rows = [
    ["نوع", isIncome ? "درآمد" : "هزینه"],
    ["مبلغ", money(t.amount_rials, currency) + (worthWords ? `  (${words})` : "")],
    ["دسته", cat.name],
    ["تاریخ", faDate(t.tx_date)],
    ["یادداشت", t.note || "—"],
  ];
  if (t.is_demo) rows.push(["نوع داده", "آزمایشی (نمونه)"]);

  const list = h("div", { class: "settings-card" });
  for (const [k, v] of rows) {
    list.appendChild(h("div", { class: "settings-row" },
      h("div", { class: "sr-main" }, h("strong", {}, v), h("small", {}, k))));
  }

  const editBtn = h("button", { type: "button", class: "btn btn-primary btn-block" }, icon("edit", 18), "ویرایش");
  const delBtn = h("button", { type: "button", class: "btn btn-danger-soft btn-block" }, icon("trash", 18), "حذف");

  editBtn.addEventListener("click", () => {
    sheet.close(true);
    openQuickAdd({
      txn: t,
      onSaved: () => { if (onChange) onChange(); },
    });
  });

  delBtn.addEventListener("click", async () => {
    const ok = await confirmDialog({
      title: "حذف تراکنش؟",
      message: "این تراکنش برای همیشه حذف می‌شود. امکان بازگردانی وجود ندارد.",
      confirmText: "حذف",
      danger: true,
    });
    if (!ok) return;
    delBtn.disabled = true;
    delBtn.replaceChildren(h("span", { class: "inline-spinner" }), "در حال حذف…");
    try {
      await api(`/transactions/${t.id}`, { method: "DELETE" });
      sheet.close(true);
      toast("تراکنش حذف شد.", "ok");
      if (onChange) onChange();
      window.dispatchEvent(new CustomEvent("taraz:saved", { detail: { deleted: true } }));
    } catch (err) {
      toast(err?.message || "حذف ناموفق بود.", "error");
      delBtn.disabled = false;
      clear(delBtn).append(icon("trash", 18), "حذف");
    }
  });

  sheet.body.append(list, h("div", { style: "display:flex;gap:8px;margin-top:16px" }, editBtn, delBtn));
  void MONTHS;
  void toFa;
}
