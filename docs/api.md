# HTTP API reference

Base URL: `http://127.0.0.1:<port>` (local) or `https://<tunnel>.lhr.life` (Telegram WebApp).

All endpoints except `GET /api/health` and `POST /api/auth` require the session from
`/api/auth`, sent **either** as the `taraz_session` cookie **or** as
`Authorization: Bearer <token>` (the frontend stores the token in `sessionStorage`
because Telegram Web runs the app in a third-party iframe where cookies may be
blocked). All mutating requests (POST/PATCH/PUT/DELETE) additionally require the
header **`X-Taraz-Client: web`** and an acceptable `Origin`/`Referer` (same host,
the tunnel host, or `https://web.telegram.org`).

## Conventions

- **Money** is integer **rials** in stored JSON (`amount_rials`). Display formatting
  (toman/rial, Persian digits) is a presentation concern; the API always stores rials.
- **Dates** are Jalali strings `YYYY-MM-DD` (ASCII digits).
- **Months** are Jalali strings `YYYY-MM` (ASCII digits), range 1178-01 … 1634-12.
- **IDs** are integers.
- Demo rows are included by default in reads; pass `include_demo=0` to exclude them.

### Error format

```json
{"error": {"code": "bad_date", "message": "تاریخ نامعتبر است."}}
```

`message` is user-facing Persian. Codes emitted by handlers include: `bad_amount`,
`bad_archived`, `bad_category`, `bad_date`, `bad_id`, `bad_json`, `bad_length`,
`bad_month`, `bad_pagination`, `bad_type`, `confirm_required`, `no_category`,
`not_found`, `too_large`, `rate_limited`, `csrf`, `origin_rejected`, `unauthorized`,
`unknown_user`, `demo_disabled`, `demo_local_only`, `no_bot_token`.
Service-level failures (category name conflict, category in use, settings) surface as
`400` with code **`invalid`** and a Persian message.

Status codes used: `200`, `201` (created), `400`, `401`, `403`, `404`, `413`, `429`,
`503`, `500`.

---

## Auth

### `POST /api/auth`

Body: `{"init_data": "<raw initData from Telegram.WebApp.initData>"}` — the raw
string exactly as Telegram produced it (`key=value&…&hash=…`). For compatibility the
`X-Telegram-Init-Data` header is also accepted when the body field is absent.

On success (`200`) the server sets `Set-Cookie: taraz_session=…` and returns:

```json
{
  "token": "<same token, also as cookie>",
  "expires_at": 1766000000,
  "demo": false,
  "user": {"id": 1, "username": "...", "first_name": "...", "last_name": "...",
            "display_name": "...", "theme": "system", "currency": "toman",
            "timezone": "Asia/Tehran", "created_at": "..."},
  "categories": [{"id": 1, "name": "خواربار", "type": "expense", "color": "#2F9E8F",
                   "icon": "cart", "archived": 0, "usage_count": 12}, ...],
  "server_time": "2026-12-13T12:00:00Z"
}
```

Identity is **only** taken from the verified `initData`. Failures (tampered hash,
wrong bot token, duplicate keys, stale `auth_date` older than the configured window,
future `auth_date`, hash not 64 hex chars) return `401` with a Persian message.
If the server has no bot token configured the endpoint returns `503 no_bot_token`.

**Local demo sign-in** — only when the process was started with `--demo` and the
request comes from a loopback address: body `{"demo": true}` creates/uses a local
demo user (response `"demo": true`). Non-loopback IPs get `403 demo_local_only`;
when demo mode is off the endpoint returns `403 demo_disabled`.

Session cookie: `taraz_session`; `HttpOnly; SameSite=Lax; Path=/; Max-Age=<ttl>`,
`Secure` added when the request arrived over HTTPS (tunnel).

### `POST /api/auth/logout`

Clears the cookie (`200 {"ok": true}`).

### `GET /api/me` (auth)

```json
{
  "user": {...}, "categories": [...], "today": "1405-09-28",
  "today_label": "جمعه ۲۸ آذر",
  "demo": {"count": 0, "months": [], "anchor_month": null, "created_at": null},
  "server_time": "...",
  "limits": {"amount_max_rials": 100000000000000, "note_max": 300,
              "colors": ["#..."], "icons": ["cart", "..."]}
}
```

Categories include archived ones (`archived: 1`) so settings can manage them; the
frontend filters them out of pickers.

---

## Dashboard & reports

### `GET /api/dashboard?month=YYYY-MM&include_demo=1` (auth)

`month` defaults to the current Jalali month. Returns:

```json
{
  "month": "1405-09",
  "month_label": "آذر ۱۴۰۵",
  "summary": {"income_rials": 0, "expense_rials": 0, "net_rials": 0,
               "tx_count": 0, "demo_count": 0},
  "recent": [/* up to 6 transactions, newest first */],
  "demo": {"count": 0, "months": [], "anchor_month": null, "created_at": null},
  "today": "1405-09-28", "today_day": 28, "weekday": "جمعه",
  "is_current_month": true
}
```

### `GET /api/reports?month=YYYY-MM&include_demo=1` (auth)

Totals, per-category breakdown with share percentages, a daily series for the month,
and previous-month comparison, plus `month_label`, `days_in_month`, `demo`. Charts in
the frontend are pure SVG/CSS; every value is also rendered as text.

---

## Transactions

A transaction row (as returned):

```json
{"id": 42, "user_id": 1, "type": "expense", "amount_rials": 2500000,
 "tx_date": "1405-09-28", "note": "نان", "is_demo": 0, "demo_seed": null,
 "idempotency_key": "qa-...", "created_at": "...", "updated_at": "...",
 "category": {"id": 1, "name": "خواربار", "color": "#2F9E8F", "icon": "cart", "type": "expense"}}
```

### `POST /api/transactions` (auth)

Body:

```json
{"amount": "250000",            // string (digits may be Persian/Arabic/Latin;
                                 // «٬» and «,» separators allowed) — interpreted in
                                 // the USER'S display currency (toman by default)
 "amount_rials": 2500000,        // alternative: explicit integer rials
 "type": "expense",              // optional; default "expense" (never income)
 "category_id": 1,               // optional; omitted → last-used for that type,
                                 // else first available; never silently income
 "date": "1405-09-28",           // optional; default today in the user's timezone
 "note": "نان",                  // optional; ≤ 300 chars
 "idempotency_key": "qa-abc"}    // optional; `[A-Za-z0-9_-]{1,64}`
```

- `201` with `{"transaction": {...}, "created": true}` on first save.
- `200` with `created: false` when the same `(user, idempotency_key)` was already
  saved — the original row is returned, nothing is duplicated.
- Amount examples: `۲۵۰٬۰۰۰`, `250,000`, `250000` are all valid; a single decimal
  point is accepted only as toman tenths and converted exactly to rials. Floats and
  non-integer rials are rejected.
- Invalid payloads: `400` with a Persian message; nothing is saved and the frontend
  keeps the form intact.

### `GET /api/transactions` (auth)

Query: `month=YYYY-MM` **or** `date_from`/`date_to`, `type=expense|income`,
`category_id=<int>`, `q=<text search in note>`, `limit` (default 25, max 100),
`offset`, `include_demo`.

Returns `{"items": [...], "total": n, "limit": 25, "offset": 0,
"summary": {"income_rials": n, "expense_rials": n, "demo_count": n}}`.
`summary` covers the whole filtered set, not just the current page.

### `GET /api/transactions/<id>` (auth) · `PATCH` · `DELETE`

- `GET` → `{"transaction": {...}}`; another user's id → `404 not_found`.
- `PATCH` — partial body; same field rules as create (only that user's row).
- `DELETE` → `{"ok": true}`; only that user's row.

---

## Settings & categories

### `PUT /api/settings` (auth)

Body (any subset): `{"currency": "toman"|"rial", "theme": "system"|"light"|"dark",
"timezone": "Asia/Tehran"}`. Returns `{"user": {...}, "categories": [...]}`.

### `POST /api/categories` (auth)

Body: `{"name": "...", "type": "expense"|"income", "color": "#RRGGBB", "icon": "cart"}`.
Name limits and color/icon allow-lists come from `/api/me` `limits`. Returns
`201 {"category": {...}}`. Duplicate name within the same type → `400 invalid`.
There is a per-user category cap (`400 invalid` when exceeded).

### `PATCH /api/categories/<id>` (auth)

Partial: `{"name"?, "color"?, "icon"?, "archived"?: true|false}` →
`{"category": {...}}`.

### `DELETE /api/categories/<id>` (auth)

- Unused category → deleted (`{"ok": true}`), last-used pointers cleared.
- Category referenced by transactions → `400 invalid` with the message
  «این دسته در تراکنش‌ها استفاده شده؛ به‌جای حذف، آن را بایگانی کنید.» — archive
  it with `PATCH {"archived": true}` so historical reports stay intact.

---

## Demo data

### `POST /api/demo/seed` (auth)

Seeds (or atomically replaces) **this user's** deterministic demo dataset across three
consecutive Jalali months ending at the current month (or `?month=YYYY-MM`). All rows
are `is_demo = 1` with per-user-unique `demo_seed` keys. Real rows are untouched;
other users' data is untouched.

Response: `{"created": 51, "months": ["1405-07","1405-08","1405-09"],
"anchor_month": "1405-09", "already_seeded": false, "demo": {...status}}`.
Repeating for the same anchor month returns `created: 0, already_seeded: true`.
(Counts vary with the deterministic plan for the anchor month.)

### `POST /api/demo/clear` (auth)

Requires body `{"confirm": true}` (else `400 confirm_required`). Deletes only this
user's demo rows and seed rows; returns `{"removed": n, "demo": {...status}}`.
Real transactions and other users' demo data are unaffected.

---

## Export

### `GET /api/export.csv?include_demo=1` (auth)

`text/csv; charset=utf-8` with a **UTF-8 BOM**, Persian headers, Jalali dates, Persian
weekday names, and amounts in the user's display currency (exact conversion).
Any cell whose text starts with `= + - @` (or a leading tab/CR) is prefixed with `'`
to neutralize spreadsheet formula injection. Filename via `Content-Disposition`:
`taraz-transactions-<jalali-date>.csv`.

---

## Health

### `GET /api/health` (no auth)

```json
{"ok": true, "api_ok": true, "app": "taraz", "version": "1.0.0", "db": "ok",
 "bot_configured": true, "tunnel": "https://....lhr.life", "tunnel_state": "up",
 "demo_mode": false, "time": "...", "uptime_seconds": 123}
```

`ok` reflects a SQLite integrity check. It exposes no user data, DB path, or secrets
(the tunnel URL is already public).
