# Frontend architecture

Vanilla ES modules, no build step, no frameworks, no external assets at runtime.
Telegram WebApp bridge is loaded from `https://telegram.org/js/telegram-web-app.js`
(the single allowed external script, whitelisted in CSP).

## Layout

```
frontend/
  index.html            # shell: view sections, SVG sprite, gates, roots
  styles/
    base.css            # tokens, resets, RTL, typography, dark theme tokens
    app.css             # components: sheet, dialog, cards, charts, settings rows
  scripts/
    app.js              # bootstrap: theme, auth gate, tab router, global shortcuts
    theme.js            # system/light/dark resolution + WebApp header sync
    lib/
      dom.js            # h()/s() element builders (allow-listed attributes)
      api.js            # fetch wrapper: Bearer token, X-Taraz-Client, ApiError
      state.js          # user/categories/month/last-used state
      fmt.js            # Persian digits, grouping, money parse/format, units
      jalali.js         # client-side Jalali calendar helpers (display only)
    ui/
      sheet.js          # bottom sheet primitive (open/close, focus trap)
      dialog.js         # confirm dialog primitive (returns a Promise<boolean>)
      toast.js          # toast stack (max 2 visible)
      quickadd.js       # quick-add / edit-transaction sheet — the core flow
    views/
      dashboard.js      # month nav, summary cards, recent list, hero add button
      transactions.js   # search, filters, pagination, list
      txrow.js          # row renderer + details sheet (edit/delete)
      reports.js        # month report: category donut+bars, daily chart, values
      settings.js       # currency/theme, categories CRUD/archive, demo, CSV, about
  assets/fonts/         # Vazirmatn Regular/Medium/Bold (woff2, bundled)
  assets/icons/         # project logo as app icons (16…512, maskable, master-512)
  assets/favicon.svg    # SVG favicon embedding the 32px PNG (data URI, self-contained)
  manifest.webmanifest  # PWA manifest (fa / rtl, standalone, local icons only)
```

## Rendering rules (important)

- **Never** assign user text with `innerHTML`. Construct nodes with `h()`/`s()`;
  strings become text nodes.
- `h(tag, attrs, ...children)`:
  - attribute names are allow-listed (`ALLOWED_ATTR`), unknown ones are dropped;
  - function-valued `on*` props are attached via `addEventListener`
    (`onclick: fn` → click listener). Inline handler strings are never set.
  - **Gotcha we hit during development:** before handlers were special-cased,
    `h("button", { onclick })` silently dropped the listener (the attribute was not
    in the allow-list), and with CSP forbidding inline handlers there was no error
    either — buttons simply did nothing. Keep the `on*`-function branch intact.
- All layout is RTL by `dir="rtl"` on `<html>`; numbers are converted to Persian
  digits at render time only (`toFa`, `groupFa`, `money`).
- Charts are pure SVG/CSS with `aria` labels; every value is also present as text
  (charts never carry information alone).
- Focus management: sheets and dialogs trap focus and restore it on close.

## App bootstrap (`app.js`)

1. Load Telegram WebApp (if present): `ready()`, `expand()`, theme params.
2. Determine theme: user setting (system/light/dark) → `theme.js`.
3. Auth: read `Telegram.WebApp.initData`; `POST /api/auth`. In local demo mode a
   visible demo button calls the same endpoint with `{"demo": true}`.
   The returned token is kept in `sessionStorage` (`api.js` sends it as Bearer).
   Cookie is also set; either works.
4. `GET /api/me` → user, categories, today; store in `state.js`.
5. Show app; render the initial view (خانه / dashboard).
6. Global: tab bar routes to views; the center `+` opens quick add; `taraz:saved`
   events refresh the current view.

## Quick add flow (`ui/quickadd.js`)

Design goals: fastest possible path to a committed transaction; never lie about
saving; never duplicate.

- Opens as a bottom sheet with the **amount input focused** (unconditionally; the
  hero button click focuses a button, so refocus happens on open + 120 ms later).
- Defaults: `type=expense`, `date=today`, `currency` = user setting, category =
  last-used expense category (never income implicitly).
- Amount preview updates live (`۲۵۰٬۰۰۰ تومان`); accepts Persian/Arabic/Latin
  digits, `٬`/`,` separators; a single decimal for toman tenths is allowed and
  stored exactly in rials.
- Presets: one tap for common amounts.
- «جزئیات بیشتر» (`<details>`) hosts category picker, date picker, note. Opening it
  focuses the note field; Enter in any non-button/summary field saves.
- The sheet has ONE prominent **ثبت** button. `idempotency_key` is generated per
  opening (`crypto.randomUUID`), so double taps / retries return the same row.
- On save: button → spinner + «در حال ثبت…»; only a 2xx closes the sheet and toasts
  «ثبت شد»; errors show a Persian line inside the sheet and keep all inputs.
- Editing reuses the same sheet (`openQuickAdd({txn})`), with amount pre-filled and
  the transaction's nested `category` object resolved against `state.categories`.

## State (`lib/state.js`)

```js
state = {
  user, todayStr, month ("YYYY-MM"),
  categories: [...],          // includes archived; pickers filter !archived
  lastExpenseCategoryId, lastIncomeCategoryId,
}
```

Helpers: `categoryById`, `categoriesOf(type)` (unarchived), `lastUsedCategory(type)`.

## Formatting (`lib/fmt.js`)

- `toFa(s)`: Latin digits → Persian digits.
- `groupFa(n)`: groups with `٬`.
- `money(rials, currency)`: exact conversion (integer divide by 10 for toman) +
  grouping + unit label.
- `parseAmountToRials(raw, currency, {allowTenth})`: returns
  `{ok, rials?, error?}`; rejects dots unless `allowTenth` in toman mode, keeps
  tenths exact. Matches server semantics.
- `rialsToInput`, `unitLabel`, `faDate` (Jalali display), `pct` for shares.
- `amountInWords(rials, currency, withLabel=true)`: Persian reading with scale
  words (`۵۰۰ هزار تومان`, `۱ میلیون و ۲۵۰ هزار تومان`). Small amounts (< 10 000
  in the display unit) stay plain digits so «۱٬۵۰۰» never becomes «۱ هزار و ۵۰۰»;
  exact toman tenths are preserved. Used in the quick-add preview (always) and the
  transaction detail sheet (only when millions/billions make words useful).
  Replaces the old «معادل ریالی» line, which read worse than the number itself.

## Jalali (`lib/jalali.js`)

Client-side calendar utilities are for **display and date picking only**:
`j2gRaw`, `g2j`, `isLeap`, `monthLength`, `addMonths`, `parseYmd`, `weekdayIndex`,
`ymString`, `ymdString`. Month lengths/leap rules mirror the server; the server
always re-validates submitted dates.

## Views

- **dashboard.js** — month navigation (`‹ ›`), metric cards (درآمد، هزینه، خالص
  ماه), recent transactions, prominent add CTA, empty state.
- **transactions.js** — debounce-free simple search on submit, type/category
  filter chips, 25-per-page pagination with «بیشتر», filtered-summary line.
- **txrow.js** — shared row renderer; tapping a row opens a details sheet with
  «ویرایش» (reopens quick add in edit mode) and «حذف» (confirm dialog → DELETE).
- **reports.js** — donut by category with legend + exact values, daily bars,
  previous-month comparison; demo banner «داده آزمایشی» when demo rows exist.
- **settings.js** — currency segmented control, theme segmented control, category
  manager (create/edit/archive/delete-if-unused), demo seed/clear with confirm
  dialogs, CSV export, about/privacy notes.

## Theming

Design tokens live in `base.css` `:root` and `[data-theme="dark"]`; `theme.js`
applies the effective theme to `<html data-theme>` and syncs the Telegram header
color when the API supports it (version warnings are benign). All colors must go
through tokens — no hardcoded hex in components (category colors are data-driven
CSS variables with a fixed allow-list).

## Constraints to preserve

- No third-party fonts/CDNs/trackers; fonts are bundled and `font-src 'self'`.
- No `eval`, no `new Function`, no inline `<script>`; CSP has no `unsafe-eval`.
- Anything user-visible must be Persian, RTL, Persian numerals, Jalali dates.
- Touch targets ≥ 44 px; the E2E suite asserts this for primary actions.
