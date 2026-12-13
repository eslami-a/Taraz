import { h, icon } from "../lib/dom.js";
import { api, apiBlob, ApiError } from "../lib/api.js";
import { state, setState } from "../lib/state.js";
import { toFa, money, monthLabel } from "../lib/fmt.js";
import { openSheet } from "../ui/sheet.js";
import { confirmDialog } from "../ui/dialog.js";
import { toast } from "../ui/toast.js";
import { applyTheme, setThemePreference } from "../theme.js";

let busy = false;

export async function renderSettings(root) {
  let me;
  try {
    me = await api("/me");
  } catch (err) {
    root.replaceChildren(h("div", { class: "empty" },
      h("div", { class: "em-ico" }, icon("alert", 26)),
      h("h3", {}, "تنظیمات بارگذاری نشد"),
      h("p", {}, err?.message || "دوباره تلاش کنید."),
      h("button", { type: "button", class: "btn btn-primary", onclick: () => { root.replaceChildren(); renderSettings(root); } }, icon("refresh", 18), "تلاش دوباره")));
    return;
  }
  setState({ categories: me.categories, today: parseYmdSafe(me.today), demo: me.demo }, "settings-sync");
  const user = me.user;

  // ------------------------------------------------------------ currency
  const curBtn = (value, label) => {
    const b = h("button", { type: "button", "aria-pressed": String(user.currency === value) }, label);
    b.addEventListener("click", async () => {
      if (busy || user.currency === value) return;
      busy = true;
      try {
        const res = await api("/settings", { method: "PUT", body: { currency: value } });
        setState({ user: res.user }, "user");
        toast(`واحد نمایش: ${label}`, "ok");
        root.replaceChildren(); renderSettings(root);
      } catch (err) { toast(err?.message || "تغییر واحد ناموفق بود.", "error"); }
      busy = false;
    });
    return b;
  };

  // -------------------------------------------------------------- theme
  const themeBtn = (value, label, ic) => {
    const b = h("button", { type: "button", "aria-pressed": String(state.theme === value) }, icon(ic, 15), label);
    b.addEventListener("click", async () => {
      setThemePreference(value);
      applyTheme(value);
      try {
        const res = await api("/settings", { method: "PUT", body: { theme: value } });
        setState({ user: res.user }, "user");
      } catch { /* theme already applied locally */ }
      root.querySelectorAll("[data-theme-seg] button").forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.themeVal === value)));
    });
    b.dataset.themeVal = value;
    return b;
  };

  // ------------------------------------------------------------ groups
  const groups = [];

  groups.push(group("نمایش", [
    row({ icon: "wallet", title: "واحد نمایش", sub: "ذخیره همیشه دقیق است", end: segmented("currency", [
      curBtn("toman", "تومان"), curBtn("rial", "ریال"),
    ]) }),
    row({ icon: "auto", title: "روشنایی", sub: "", end: segmented("theme", [
      themeBtn("system", "سیستم", "auto"), themeBtn("light", "روشن", "sun"), themeBtn("dark", "تاریک", "moon"),
    ]), attrs: { "data-theme-seg": "" } }),
  ]));

  // ---------------------------------------------------------- categories
  const cats = me.categories;
  const expenseCats = cats.filter((c) => c.type === "expense");
  const incomeCats = cats.filter((c) => c.type === "income");
  const catSection = h("div", { class: "settings-group" },
    h("div", { class: "section-head", style: "margin:0 4px 8px" },
      h("h2", { style: "margin:0" }, "دسته‌ها"),
      h("button", { type: "button", class: "section-link", onclick: () => openCategoryEditor(null, root) }, icon("plus", 15), "دسته جدید")),
    h("div", { class: "settings-card" },
      h("div", { style: "padding:12px 16px 8px", class: "chart-title" }, "هزینه‌ها"),
      h("div", { style: "padding:0 12px 10px" }, catList(expenseCats, root)),
      h("div", { style: "padding:12px 16px 8px;border-top:1px solid var(--line)", class: "chart-title" }, "درآمدها"),
      h("div", { style: "padding:0 12px 12px" }, catList(incomeCats, root)))
  );

  // ---------------------------------------------------------------- demo
  const demo = me.demo;
  const demoSection = h("div", { class: "settings-group" },
    h("h2", {}, "داده آزمایشی"),
    h("div", { class: "demo-box" },
      h("h3", {}, "دیدن گزارش چندماهه"),
      h("p", {}, "تراکنش نمونه در سه ماه شمسی (شامل ماه جاری)، جدا از داده‌های واقعی و با نشان «آزمایشی»."),
      h("div", { class: "demo-actions" },
        h("button", {
          type: "button", class: "btn btn-secondary", id: "demo-seed",
          onclick: async (e) => seedDemo(e.currentTarget, root),
        }, icon("flask", 18), demo.count ? "بازسازی داده آزمایشی" : "ساخت داده آزمایشی"),
        demo.count
          ? h("button", {
              type: "button", class: "btn btn-danger-soft", id: "demo-clear",
              onclick: () => clearDemo(root),
            }, icon("trash", 18), "حذف داده‌های آزمایشی")
          : ""),
      h("div", { class: "demo-status" }, demoStatusText(demo)))
  );

  // -------------------------------------------------------------- export
  const exportSection = h("div", { class: "settings-group" },
    h("h2", {}, "خروجی و پشتیبان"),
    h("div", { class: "settings-card" },
      row({
        icon: "download", title: "خروجی CSV", sub: "همه تراکنش‌های شما (UTF-8 با BOM، سازگار با اکسل فارسی)",
        asButton: true, onclick: (e) => downloadCsv(e.currentTarget),
      }),
      row({
        icon: "info", title: "پشتیبان‌گیری", sub: "خودکار در database/backups",
        asButton: false, end: h("span", { class: "chip" }, "محلی"),
      }),
      row({
        icon: "lock", title: "CSV پشتیبان کامل نیست", sub: "برای بازگردانی، از فایل پشتیبان استفاده کنید",
        asButton: false,
      }))
  );

  // --------------------------------------------------------------- about
  const aboutSection = h("div", { class: "settings-group" },
    h("h2", {}, "درباره"),
    h("div", { class: "settings-card" },
      row({ icon: "wallet", title: "حساب تلگرام", sub: user.display_name + (user.username ? ` · @${user.username}` : ""), asButton: false }),
      row({ icon: "info", title: "نسخه", sub: "تَراز ۱٫۰ — نسخهٔ نمایشی/محلی", asButton: false }),
      row({
        icon: "sparkles", title: "لوگوی ربات", sub: "تغییر عکس پروفایل ربات در BotFather",
        asButton: true,
        onclick: () => {
          // Bots cannot set their own profile photo via the Bot API; BotFather owns it.
          const tg = window.Telegram?.WebApp;
          try {
            if (tg?.openTelegramLink) tg.openTelegramLink("https://t.me/BotFather");
            else window.open("https://t.me/BotFather", "_blank", "noopener");
          } catch { /* ignore */ }
          toast("در BotFather: /setuserpic را بزنید و لوگوی پروژه را آپلود کنید.", "ok", { duration: 5200 });
        },
      }),
      h("div", { class: "ai-note" }, icon("sparkles", 19),
        h("div", {},
          h("strong", { style: "display:block;color:var(--text);margin-bottom:2px" }, "دستیار هوشمند: به‌زودی"),
          "این نسخه به هیچ سرویس هوش مصنوعی متصل نیست.")),
      h("div", { class: "about-box" },
        h("div", {}, "نمونهٔ شخصی — نه محصول رسمی. آدرس عمومی موقت است؛ راهنمای پشتیبان‌گیری در README.")))
  );

  root.replaceChildren(
    h("div", { class: "page-head" },
      h("div", {},
        h("div", { class: "page-title" }, "تنظیمات"),
        h("div", { class: "page-sub" }, `سلام ${user.display_name}`))),
    ...groups.map((g) => g.el),
    catSection,
    demoSection,
    exportSection,
    aboutSection
  );
}

// ---------------------------------------------------------------- helpers
function group(title, children) {
  const el = h("div", { class: "settings-group" }, h("h2", {}, title), h("div", { class: "settings-card" }, children));
  return { el };
}

function row({ icon: ic, title, sub, end, asButton = false, onclick, attrs = {} }) {
  const el = h(asButton ? "button" : "div", {
    ...(asButton ? { type: "button" } : {}),
    class: "settings-row",
    ...attrs,
  },
    h("span", { class: "sr-ico" }, icon(ic, 19)),
    h("span", { class: "sr-main" }, h("strong", {}, title), sub ? h("small", {}, sub) : null),
    end ? h("span", { class: "sr-end" }, end) : null
  );
  if (asButton && onclick) el.addEventListener("click", onclick);
  return el;
}

function segmented(name, buttons) {
  return h("span", { class: "seg", role: "group", "aria-label": name }, buttons);
}

function parseYmdSafe(ymd) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(ymd || "");
  return m ? [+m[1], +m[2], +m[3]] : state.today;
}

function catList(categories, root) {
  if (!categories.length) return h("p", { class: "save-hint", style: "text-align:start" }, "دسته‌ای نیست.");
  return h("div", { class: "cat-manage" }, categories.map((c) =>
    h("div", { class: `cat-item${c.archived ? " archived" : ""}` },
      h("span", { class: "ci", style: `--cat:${c.color}` }, icon(c.icon || "tag", 18)),
      h("span", { class: "ci-name" }, c.name,
        h("small", {}, `${toFa(c.usage_count || 0)} تراکنش${c.archived ? " · بایگانی" : ""}`)),
      h("button", {
        type: "button", class: "mini-btn", "aria-label": `ویرایش ${c.name}`, title: "ویرایش",
        onclick: () => openCategoryEditor(c, root),
      }, icon("edit", 17)),
      h("button", {
        type: "button", class: "mini-btn", "aria-label": c.archived ? `بازگردانی ${c.name}` : `بایگانی ${c.name}`,
        title: c.archived ? "بازگردانی" : "بایگانی",
        onclick: () => toggleArchive(c, root),
      }, icon(c.archived ? "refresh" : "archive", 17))))
  );
}

async function toggleArchive(c, root) {
  try {
    await api(`/categories/${c.id}`, { method: "PATCH", body: { archived: !c.archived } });
    toast(c.archived ? "دسته بازگردانی شد." : "دسته بایگانی شد؛ تراکنش‌های قبلی حفظ می‌شوند.", "ok");
    root.replaceChildren(); renderSettings(root);
  } catch (err) { toast(err?.message || "تغییر وضعیت ناموفق بود.", "error"); }
}

function openCategoryEditor(cat, root) {
  const isEdit = Boolean(cat);
  const sheet = openSheet({ title: isEdit ? "ویرایش دسته" : "دسته جدید" });
  const icons = ["tag", "basket", "cup", "car", "home", "heart", "shirt", "sparkle", "book", "wifi", "gift", "wallet", "laptop", "chart", "plus", "star", "phone", "plane", "medal", "leaf"];
  let selectedIcon = cat?.icon || "tag";
  let selectedColor = cat?.color || "#2F9E8F";
  let selectedType = cat?.type || "expense";

  const nameInput = h("input", { class: "input", value: cat?.name || "", placeholder: "نام دسته", "aria-label": "نام دسته", maxlength: "40" });

  const typeExp = h("button", { type: "button", class: "fchip", "aria-pressed": String(selectedType === "expense") }, "هزینه");
  const typeInc = h("button", { type: "button", class: "fchip", "aria-pressed": String(selectedType === "income") }, "درآمد");
  typeExp.addEventListener("click", () => {
    selectedType = "expense";
    typeExp.setAttribute("aria-pressed", "true"); typeInc.setAttribute("aria-pressed", "false");
  });
  typeInc.addEventListener("click", () => {
    selectedType = "income";
    typeExp.setAttribute("aria-pressed", "false"); typeInc.setAttribute("aria-pressed", "true");
  });

  const iconGrid = h("div", { class: "picker-grid", role: "group", "aria-label": "آیکون" });
  const iconButtons = icons.map((name) => {
    const b = h("button", {
      type: "button", class: "picker-cat", "aria-pressed": String(name === selectedIcon),
      style: "min-height:56px;padding:6px 2px", "aria-label": "آیکون " + name,
    }, h("span", { class: "pi", style: "--cat:var(--brand)" }, icon(name, 20)));
    b.addEventListener("click", () => {
      selectedIcon = name;
      iconButtons.forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    });
    iconGrid.appendChild(b);
    return b;
  });

  const colorWrap = h("div", { class: "filter-chips", role: "group", "aria-label": "رنگ" });
  const colorSwatches = ["#2F9E8F", "#D98E4A", "#5B8DEF", "#B07CC6", "#E06C75", "#C9A227", "#7C6FD6", "#4E9CA8", "#8A7F6B", "#C76B98", "#7E8B99", "#2E9E5B", "#3C8FCE", "#B08A2E", "#6E8B74", "#5A6672"].map((color) => {
    const b = h("button", {
      type: "button", "aria-pressed": String(color === selectedColor), "aria-label": "رنگ " + color,
      style: `width:28px;height:28px;border-radius:50%;background:${color};border:2.5px solid ${color === selectedColor ? "var(--text)" : "transparent"};padding:0`,
    });
    b.addEventListener("click", () => {
      selectedColor = color;
      colorSwatches.forEach((x) => x.style.border = "2.5px solid transparent");
      b.style.border = "2.5px solid var(--text)";
    });
    colorWrap.appendChild(b);
    return b;
  });

  const errorLine = h("div", { class: "qa-err", role: "alert" });
  const saveBtn = h("button", { type: "button", class: "save-btn" }, isEdit ? "ذخیره تغییرات" : "ساخت دسته");
  const deleteBtn = isEdit && (cat.usage_count || 0) === 0
    ? h("button", { type: "button", class: "btn btn-danger-soft btn-block", style: "margin-top:10px" }, icon("trash", 18), "حذف دسته")
    : null;

  sheet.body.append(
    h("div", { style: "display:flex;flex-direction:column;gap:12px" },
      nameInput,
      isEdit ? h("p", { class: "save-hint", style: "text-align:start" }, "نوع دسته پس از ساخت قابل تغییر نیست.") : h("div", { class: "filter-chips" }, typeExp, typeInc),
      h("div", {}, h("p", { class: "chart-title", style: "margin-bottom:8px" }, "آیکون"), iconGrid),
      h("div", {}, h("p", { class: "chart-title", style: "margin-bottom:8px" }, "رنگ"), colorWrap),
      errorLine)
  );
  const footWrap = h("div", {}, saveBtn);
  if (deleteBtn) footWrap.appendChild(deleteBtn);
  sheet.setFoot(footWrap);

  saveBtn.addEventListener("click", async () => {
    errorLine.textContent = "";
    const name = nameInput.value.trim();
    if (!name) { errorLine.textContent = "نام دسته را وارد کنید."; nameInput.focus(); return; }
    saveBtn.disabled = true;
    saveBtn.textContent = "در حال ذخیره…";
    try {
      if (isEdit) {
        await api(`/categories/${cat.id}`, { method: "PATCH", body: { name, icon: selectedIcon, color: selectedColor } });
      } else {
        await api("/categories", { method: "POST", body: { name, type: selectedType, icon: selectedIcon, color: selectedColor } });
      }
      sheet.close(true);
      toast(isEdit ? "دسته ذخیره شد." : "دسته ساخته شد.", "ok");
      root.replaceChildren(); renderSettings(root);
    } catch (err) {
      errorLine.textContent = err?.message || "ذخیره ناموفق بود.";
      saveBtn.disabled = false;
      saveBtn.textContent = isEdit ? "ذخیره تغییرات" : "ساخت دسته";
    }
  });

  if (deleteBtn) {
    deleteBtn.addEventListener("click", async () => {
      const ok = await confirmDialog({
        title: "حذف دسته؟", message: "این دسته در هیچ تراکنشی استفاده نشده و برای همیشه حذف می‌شود.",
        confirmText: "حذف", danger: true,
      });
      if (!ok) return;
      try {
        await api(`/categories/${cat.id}`, { method: "DELETE" });
        sheet.close(true);
        toast("دسته حذف شد.", "ok");
        root.replaceChildren(); renderSettings(root);
      } catch (err) { errorLine.textContent = err?.message || "حذف ناموفق بود."; }
    });
  }
}

function demoStatusText(demo) {
  if (!demo || !demo.count) return "در حال حاضر داده آزمایشی برای این حساب وجود ندارد.";
  const months = (demo.months || []).map((m) => monthLabel(m)).join("، ");
  return `${toFa(demo.count)} تراکنش نمونه در ${months}.`;
}

async function seedDemo(btn, root) {
  if (busy) return;
  const ok = await confirmDialog({
    title: "ساخت داده آزمایشی",
    message: "برای حساب شما تراکنش‌های نمونه در سه ماه شمسی ساخته می‌شود (با نشان «آزمایشی»). این کار فقط روی داده‌های همین حساب اثر دارد و تراکنش‌های واقعی دست‌نخورده می‌مانند.",
    confirmText: "بساز",
  });
  if (!ok) return;
  busy = true;
  btn.disabled = true;
  btn.replaceChildren(h("span", { class: "inline-spinner" }), "در حال ساخت…");
  try {
    const res = await api("/demo/seed", { method: "POST" });
    toast(res.created ? `${toFa(res.created)} تراکنش نمونه ساخته شد.` : "داده آزمایشی از قبل موجود است.", "ok");
    root.replaceChildren(); renderSettings(root);
  } catch (err) {
    toast(err?.message || "ساخت داده آزمایشی ناموفق بود.", "error");
    btn.disabled = false;
    btn.replaceChildren(icon("flask", 18), "ساخت داده آزمایشی");
  }
  busy = false;
}

async function clearDemo(root) {
  if (busy) return;
  const ok = await confirmDialog({
    title: "حذف داده‌های آزمایشی؟",
    message: "همه تراکنش‌های نمونهٔ این حساب حذف می‌شوند. تراکنش‌های واقعی شما دست‌نخورده می‌مانند. این عمل قابل بازگشت نیست.",
    confirmText: "حذف نمونه‌ها", danger: true,
  });
  if (!ok) return;
  busy = true;
  try {
    const res = await api("/demo/clear", { method: "POST", body: { confirm: true } });
    toast(`${toFa(res.removed)} تراکنش نمونه حذف شد.`, "ok");
    root.replaceChildren(); renderSettings(root);
  } catch (err) {
    toast(err?.message || "حذف ناموفق بود.", "error");
  }
  busy = false;
}

async function downloadCsv(btn) {
  btn.disabled = true;
  try {
    const blob = await apiBlob("/export.csv");
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `taraz-${state.todayStr || "export"}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
    toast("فایل CSV آماده شد.", "ok");
  } catch (err) {
    const msg = err instanceof ApiError ? err.message : "خروجی ناموفق بود.";
    toast(msg, "error");
  }
  btn.disabled = false;
}

void money;
