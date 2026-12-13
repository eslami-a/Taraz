// Quick add — the primary product surface.
//
// Fast path: tap + (or the hero button), type 250000, tap ثبت (or press Enter).
// Defaults: expense · today · toman/rial (user setting) · last-used expense
// category. Everything optional lives behind small one-tap controls, and the
// form never blocks on confirmation dialogs.
import { h, icon } from "../lib/dom.js";
import { openSheet } from "./sheet.js";
import { toast } from "./toast.js";
import { api, ApiError } from "../lib/api.js";
import { state, lastUsedCategory, categoryById } from "../lib/state.js";
import {
  money, amountInWords, parseAmountToRials, rialsToInput, unitLabel, faDate, toFa, toLatin, MONTHS,
} from "../lib/fmt.js";
import { ymdString, monthLength, weekdayIndex, parseYmd } from "../lib/jalali.js";

const PRESETS_TOMAN = [50_000, 100_000, 200_000, 500_000, 1_000_000];
const PRESETS_RIAL = [500_000, 1_000_000, 2_000_000, 5_000_000];

let editingTxn = null;

export function openQuickAdd({ txn = null, onSaved } = {}) {
  editingTxn = txn;
  const isEdit = Boolean(txn);
  const currency = state.user?.currency || "toman";

  const getT = () => window.__tarazStart ?? performance.now();

  // ------------------------------------------------------------------ state
  let txnType = txn ? txn.type : "expense";
  // API rows carry a nested `category` object; fall back to category_id for
  // payloads shaped like the save response.
  let category = txn
    ? (txn.category ? categoryById(txn.category.id) || txn.category : categoryById(txn.category_id))
    : lastUsedCategory(txnType);
  let dateStr = txn ? txn.tx_date : state.todayStr;
  let saving = false;
  // Stored amounts are integer rials; a legacy/exact value not divisible by 10
  // is edited with one decimal digit preserved (never rounded).
  const allowTenth = Boolean(isEdit && currency === "toman" && txn.amount_rials % 10 !== 0);
  const idemKey = "qa-" + (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(36).slice(2));

  // ------------------------------------------------------------------- UI
  const sheet = openSheet({
    title: isEdit ? "ویرایش تراکنش" : "ثبت سریع",
    labelledBy: "qa-title",
  });
  sheet.el.classList.add("quick-add");

  // type switch
  const typeExp = h("button", { type: "button", "data-type": "expense", "aria-pressed": String(txnType === "expense") }, icon("minus", 17), "هزینه");
  const typeInc = h("button", { type: "button", "data-type": "income", "aria-pressed": String(txnType === "income") }, icon("plus", 17), "درآمد");
  const typeSwitch = h("div", { class: "qa-type", role: "group", "aria-label": "نوع تراکنش" }, typeExp, typeInc);

  // amount
  const amountInput = h("input", {
    class: "qa-amount",
    id: "qa-amount",
    type: "text",
    inputmode: "numeric",
    enterkeyhint: "done",
    autocomplete: "off",
    autocapitalize: "off",
    spellcheck: "false",
    placeholder: "مبلغ",
    "aria-label": "مبلغ به " + unitLabel(currency),
    dir: "ltr",
    maxlength: "18",
  });
  if (isEdit) amountInput.value = rialsToInput(txn.amount_rials, currency);

  const unitChip = h("span", { class: "qa-unit", "aria-hidden": "true" }, unitLabel(currency));
  const preview = h("div", { class: "qa-preview", "aria-live": "polite" });
  const errorLine = h("div", { class: "qa-err", role: "alert" });
  const amountBox = h("div", { class: "qa-amount-box" }, amountInput);
  const amountWrap = h("div", { class: "qa-amount-wrap" }, amountBox, unitChip);

  const presetsWrap = h("div", { class: "presets", role: "group", "aria-label": "مبلغ‌های پیشنهادی" });
  const presets = currency === "rial" ? PRESETS_RIAL : PRESETS_TOMAN;
  for (const value of presets) {
    const btn = h("button", { type: "button" }, money(value * 10, currency, false));
    btn.addEventListener("click", () => {
      amountInput.value = String(value);
      handleAmountInput();
      amountInput.focus();
    });
    presetsWrap.appendChild(btn);
  }

  // category picker row
  const catIconBox = h("span", { class: "pick-ico" });
  const catName = h("span", {});
  const catPick = h(
    "button",
    { type: "button", class: "qa-pick", id: "qa-category-btn" },
    catIconBox,
    h("span", { class: "pick-main" }, h("small", {}, "دسته"), catName),
    h("span", { class: "pick-chev" }, icon("chevron-left", 18))
  );

  // date picker row
  const datePick = h(
    "button",
    { type: "button", class: "qa-pick", id: "qa-date-btn" },
    h("span", { class: "pick-ico" }, icon("calendar", 19)),
    h("span", { class: "pick-main" }, h("small", {}, "تاریخ (شمسی)"), h("span", { id: "qa-date-label" })),
    h("span", { class: "pick-chev" }, icon("chevron-left", 18))
  );

  // note + more
  const noteInput = h("input", {
    type: "text",
    maxlength: "300",
    placeholder: "یادداشت (اختیاری)",
    "aria-label": "یادداشت (اختیاری)",
    value: txn?.note || "",
  });
  const more = h(
    "details",
    { class: "qa-more" },
    h("summary", {}, icon("chevron-left", 15), "یادداشت و گزینه‌های بیشتر"),
    h("div", { class: "more-body" }, h("div", { class: "qa-note" }, noteInput))
  );
  // Keyboard-first: opening the note editor focuses the text field (Enter in it
  // saves). Uses the native toggle event; a short fallback covers browsers that
  // dispatch it late.
  const focusNote = () => {
    if (more.open) setTimeout(() => noteInput.focus(), 0);
  };
  more.addEventListener("toggle", focusNote);
  setTimeout(focusNote, 150);
  const summaryEl = more.querySelector("summary");
  summaryEl.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      e.stopPropagation();
      more.open = !more.open;
    }
  });

  // Enter anywhere in the sheet (except the summary, which toggles) saves.
  sheet.el.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || e.defaultPrevented || e.shiftKey || e.ctrlKey || e.metaKey) return;
    const tag = (e.target?.tagName || "").toLowerCase();
    if (tag === "summary" || tag === "textarea" || tag === "button") return;
    e.preventDefault();
    submit();
  });

  // save
  const saveBtn = h("button", { type: "button", class: "save-btn", id: "qa-save" }, isEdit ? "ذخیره تغییرات" : "ثبت");
  const hint = h("p", { class: "save-hint" }, isEdit ? "بعد از ذخیره، فهرست و گزارش‌ها به‌روزرسانی می‌شوند." : "Enter را بزنید یا دکمهٔ ثبت را لمس کنید.");

  sheet.body.append(
    typeSwitch,
    amountWrap,
    preview,
    errorLine,
    presetsWrap,
    h("div", { class: "qa-meta" }, catPick, datePick),
    more
  );
  sheet.setFoot(saveBtn, hint);

  // ------------------------------------------------------------- rendering
  function renderTypeButtons() {
    typeExp.setAttribute("aria-pressed", String(txnType === "expense"));
    typeInc.setAttribute("aria-pressed", String(txnType === "income"));
  }

  function renderCategory() {
    if (!category) {
      catIconBox.replaceChildren(icon("tag", 19));
      catName.textContent = "انتخاب دسته";
      return;
    }
    catIconBox.replaceChildren(icon(category.icon || "tag", 19));
    catIconBox.style.setProperty("--cat", category.color);
    catName.textContent = category.name;
  }

  function renderDate() {
    sheet.body.querySelector("#qa-date-label").textContent = faDate(dateStr);
  }

  function handleAmountInput() {
    const raw = amountInput.value;
    errorLine.textContent = "";
    const parsed = parseAmountToRials(raw, currency, { allowTenth });
    if (!raw.trim()) {
      preview.textContent = "";
      return;
    }
    if (!parsed.ok) {
      preview.textContent = "";
      return;
    }
    // Human-readable reading of the amount, e.g. «۵۰۰ هزار تومان».
    // While editing a legacy tenth value the exact stored rials also matter.
    const words = amountInWords(parsed.rials, currency);
    if (allowTenth && parsed.rials % 10 !== 0) {
      preview.replaceChildren(
        h("b", {}, words || money(parsed.rials, currency)),
        " · ",
        money(parsed.rials, "rial")
      );
      return;
    }
    preview.replaceChildren(h("b", {}, words || ""));
  }

  amountInput.addEventListener("input", handleAmountInput);
  amountInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); submit(); }
  });
  amountInput.addEventListener("focus", () => {
    amountInput.select();
  });

  // type switching resets the category if it no longer matches
  [typeExp, typeInc].forEach((btn) => {
    btn.addEventListener("click", () => {
      const newType = btn.dataset.type;
      if (newType === txnType) return;
      txnType = newType;
      renderTypeButtons();
      if (!category || category.type !== txnType) {
        category = lastUsedCategory(txnType);
        renderCategory();
      }
    });
  });

  // category picker sheet
  catPick.addEventListener("click", () => {
    const picker = openSheet({ title: "انتخاب دسته", labelledBy: "cat-picker-title", nested: true });
    picker.el.querySelector(".sheet-title").id = "cat-picker-title";
    const grid = h("div", { class: "picker-grid" });
    const cats = state.categories.filter((c) => c.type === txnType && !c.archived);
    for (const c of cats) {
      const b = h(
        "button",
        { type: "button", class: "picker-cat", "aria-pressed": String(category?.id === c.id) },
        h("span", { class: "pi", style: `--cat:${c.color}` }, icon(c.icon || "tag", 22)),
        h("span", { class: "cname" }, c.name)
      );
      b.addEventListener("click", () => {
        category = c;
        renderCategory();
        picker.close(true);
      });
      grid.appendChild(b);
    }
    picker.body.append(grid);
    if (!cats.length) {
      picker.body.append(h("p", { class: "save-hint" }, "دسته‌ای از این نوع ندارید؛ از تنظیمات اضافه کنید."));
    }
  });

  // date picker sheet
  datePick.addEventListener("click", () => {
    const chosen = openDatePicker(dateStr);
    chosen.then((value) => {
      if (value) { dateStr = value; renderDate(); }
    });
  });

  // ------------------------------------------------------------------ save
  async function submit() {
    if (saving) return;
    errorLine.textContent = "";
    const parsed = parseAmountToRials(amountInput.value, currency, { allowTenth });
    if (!parsed.ok) {
      errorLine.textContent = parsed.error;
      amountInput.focus();
      return;
    }
    if (!category) {
      errorLine.textContent = "یک دسته انتخاب کنید.";
      return;
    }
    saving = true;
    saveBtn.disabled = true;
    const restore = saveBtn.replaceChildren;
    // NOTE: we only show a *saving* indicator here; success is shown after the
    // server confirms the commit.
    saveBtn.replaceChildren(h("span", { class: "spin", "aria-hidden": "true" }), isEdit ? "در حال ذخیره…" : "در حال ثبت…");

    const payload = {
      type: txnType,
      amount_rials: parsed.rials,
      category_id: category.id,
      date: dateStr,
      note: noteInput.value.trim() || null,
    };
    try {
      let result;
      if (isEdit) {
        result = await api(`/transactions/${txn.id}`, { method: "PATCH", body: payload });
      } else {
        payload.idempotency_key = idemKey;
        result = await api("/transactions", { method: "POST", body: payload });
      }
      // Persist last-used category only after a confirmed save.
      if (state.user) {
        const col = txnType === "income" ? "last_income_category_id" : "last_expense_category_id";
        state.user[col] = category.id;
      }
      const elapsed = (performance.now() - getT()) / 1000;
      window.__tarazLastSave = { elapsed, savedAt: Date.now() };
      sheet.close(true);
      toast(isEdit ? "تراکنش ویرایش شد." : "تراکنش ثبت شد.", "ok");
      if (onSaved) onSaved(result.transaction, { created: result.created !== false });
      window.dispatchEvent(new CustomEvent("taraz:saved", { detail: { transaction: result.transaction, editing: isEdit } }));
    } catch (err) {
      // Keep everything the user typed; offer a retry without re-typing.
      const message = err instanceof ApiError ? err.message : "ثبت ناموفق بود؛ دوباره تلاش کنید.";
      errorLine.textContent = message;
      saveBtn.replaceChildren(isEdit ? "ذخیره تغییرات" : "ثبت");
      saveBtn.disabled = false;
      saving = false;
      if (err?.code === "auth_expired" || err?.code === "expired") {
        window.dispatchEvent(new CustomEvent("taraz:auth-expired"));
      }
      if (err instanceof ApiError && err.status >= 500) toast("خطای موقت سرور؛ دوباره تلاش کنید.", "error");
    }
    void restore;
  }

  saveBtn.addEventListener("click", submit);
  renderTypeButtons();
  renderCategory();
  renderDate();

  // Open the keyboard immediately: the amount field is the whole point of this
  // screen, so it takes focus unconditionally (tap targets remain available).
  const focusAmount = () => {
    try {
      amountInput.focus({ preventScroll: true });
      amountInput.select();
    } catch { /* older engines */ }
  };
  requestAnimationFrame(focusAmount);
  setTimeout(focusAmount, 120);

  return sheet;
}

// ---------------------------------------------------------------------------
export function openDatePicker(initialYmd) {
  return new Promise((resolve) => {
    const cur = parseYmd(initialYmd) || state.today;
    let [vy, vm] = [cur[0], cur[1]];
    let selected = initialYmd;
    let done = false;

    const picker = openSheet({ title: "انتخاب تاریخ", labelledBy: "date-picker-title", nested: true });
    picker.el.querySelector(".sheet-title").id = "date-picker-title";
    picker._onClose = () => { if (!done) resolve(null); };

    const quick = h("div", { class: "date-quick" });
    const quickDefs = [
      ["امروز", state.todayStr],
      ["دیروز", offsetDay(state.todayStr, -1)],
    ];
    for (const [label, value] of quickDefs) {
      const b = h("button", { type: "button", "aria-pressed": String(value === selected) }, label);
      b.addEventListener("click", () => { close(value); });
      quick.appendChild(b);
    }

    const head = h("div", { class: "cal-head" });
    const grid = h("div", { class: "cal-grid" });

    function render() {
      head.replaceChildren(
        h("button", {
          type: "button", class: "icon-btn", "aria-label": "ماه بعد",
          onclick: () => { [vy, vm] = addM(vy, vm, 1); render(); },
        }, icon("chevron-left", 18)),
        h("strong", {}, `${MONTHS[vm - 1]} ${toFa(vy)}`),
        h("button", {
          type: "button", class: "icon-btn", "aria-label": "ماه قبل",
          onclick: () => { [vy, vm] = addM(vy, vm, -1); render(); },
        }, icon("chevron-right", 18))
      );
      grid.replaceChildren();
      ["ش", "ی", "د", "س", "چ", "پ", "ج"].forEach((d) => grid.appendChild(h("div", { class: "cal-dow" }, d)));
      const len = monthLength(vy, vm);
      const firstIdx = weekdayIndex(vy, vm, 1);
      for (let i = 0; i < firstIdx; i += 1) grid.appendChild(h("div", { class: "cal-day blank" }));
      for (let day = 1; day <= len; day += 1) {
        const value = ymdString(vy, vm, day);
        const isToday = value === state.todayStr;
        const b = h("button", {
          type: "button",
          class: "cal-day" + (isToday ? " today" : ""),
          "aria-pressed": String(value === selected),
          "aria-label": `${toFa(day)} ${MONTHS[vm - 1]}`,
        }, toFa(day));
        b.addEventListener("click", () => close(value));
        grid.appendChild(b);
      }
    }

    function close(value) {
      if (done) return;
      done = true;
      picker.close(true);
      resolve(value);
    }

    picker.body.append(quick, head, grid);
    render();
  });
}

function addM(y, m, d) {
  const total = y * 12 + (m - 1) + d;
  return [Math.floor(total / 12), ((total % 12) + 12) % 12 + 1];
}

function offsetDay(ymd, delta) {
  const p = parseYmd(ymd);
  if (!p) return ymd;
  const [jy, jm, jd] = p;
  let y = jy, m = jm, d = jd + delta;
  if (d < 1) {
    [y, m] = addM(jy, jm, -1);
    d = monthLength(y, m);
  } else if (d > monthLength(y, m)) {
    [y, m] = addM(jy, jm, 1);
    d = 1;
  }
  return ymdString(y, m, d);
}

export { offsetDay };
