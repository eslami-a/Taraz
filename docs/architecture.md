# Architecture

## High-level shape

```
Telegram client
   │  opens https://<tunnel>.lhr.life  (WebApp button payload)
   ▼
localhost.run SSH tunnel ──► proxy bridge (HTTP CONNECT to v2rayN) ──► 127.0.0.1:<port>
   │
   ▼
Python HTTP server (ThreadingHTTPServer, app/server/http_app.py)
   ├── static files: frontend/ (allow-list, no traversal)
   ├── /api/* routes → services/ → db/db.py (SQLite, WAL)
   └── headers: CSP, nosniff, no-referrer, Permissions-Policy (app/security/http_security.py)

Telegram Bot API (long polling, app/bot/telegram_bot.py)
   └── sets chat menu button + /start inline WebApp URL = current tunnel URL
```

Everything runs in one Python process (`app/main.py`): HTTP server thread, tunnel
subprocess manager, and bot polling thread. Only the standard library is used.

## Module map

| Path | Responsibility |
|---|---|
| `app/main.py` | CLI entrypoint, token acquisition, logging setup, startup/shutdown backups, wiring |
| `app/config.py` | TOML (stdlib `tomllib`) + `TARAZ_*` env overrides + `CONFIG_EXAMPLE` |
| `app/lib/jalali.py` | Jalali↔Gregorian conversion, leap rules, month lengths, weekday index (Sat=0), strict `parse_ymd` (ASCII digits only) |
| `app/lib/money.py` | Integer-rial helpers: `MAX_AMOUNT_RIALS = 10^14`, `parse_positive_int` (Persian/Arabic/Latin digits), `format_number_fa` (Persian digits + Arabic thousands separator), `amount_for_display` (toman tenths) |
| `app/lib/csvsafe.py` | Formula-injection neutralization for CSV cells |
| `app/lib/text.py` | Note/category text normalization & limits |
| `app/lib/tzutil.py` | Timezone resolution, "today" derivation per user timezone |
| `app/db/db.py` | `Database` wrapper: WAL, `connect()`, `query()`, `tx()` (immediate transaction), `backup_to()` (SQLite backup API) |
| `database/migrations/001_init.sql` | Schema (executed idempotently on start) |
| `app/security/initdata.py` | Official Telegram HMAC verification; duplicate-key rejection, 64-hex hash check, auth_date window |
| `app/security/session.py` | Signed session tokens (HMAC + expiry), cookie name/TTL, `load_or_create_secret` |
| `app/security/http_security.py` | CSP builder + static security headers |
| `app/server/http_app.py` | Router (`_route` decorator), request parsing (`Request`), CSRF/origin checks, rate limiting, handlers, static serving, access logs |
| `app/services/transactions.py` | Create (idempotent), list (filters/pagination), get/update/delete, last-used category update |
| `app/services/categories.py` | List/create/update/delete; archive-instead-of-delete rule |
| `app/services/reports.py` | `dashboard_summary`, `month_report` (totals, category breakdown, daily series, prev-month comparison) |
| `app/services/demo.py` | Deterministic demo plan across 3 Jalali months; seed (replace-in-one-tx) / status / clear |
| `app/services/export.py` | CSV export (BOM, safe cells, Persian headers) |
| `app/services/backup.py` | Consistent backups (`VACUUM INTO`), pruning, restore instructions |
| `app/services/users.py` | Upsert user from verified identity, settings update, seeded default categories |
| `app/bot/telegram_bot.py` | getUpdates polling, `/start` → inline WebApp button with current URL, chat menu button refresh |
| `app/tunnel/runner.py` | SSH reverse tunnel to localhost.run, loopback CONNECT bridge through v2rayN, URL parsing, bounded reconnects |
| `app/ai/interface.py` | Deliberately disabled AI boundary (config flags + typed stubs; no network code) |
| `frontend/` | Vanilla ES-module app: `scripts/lib` (dom, api, state, fmt, jalali), `scripts/ui` (sheet, dialog, toast, quickadd), `scripts/views` (dashboard, transactions, txrow, reports, settings), `theme.js`, `app.js` |
| `tests/` | pytest backend, node frontend logic, Playwright E2E (see `testing.md`) |

## Request lifecycle (mutations)

1. Socket accept (thread per connection).
2. `Request` parses method/path/query/body (bounded, default 64 KiB max body → 413).
3. Global checks: security headers are applied to every response; for mutating
   methods the server enforces:
   - `Origin`/`Referer` must be same-host, the tunnel host, or `web.telegram.org`
     (`origin_guard`), else 403.
   - `X-Taraz-Client: web` header required (CSRF belt-and-braces), else 403.
   - Per-IP write rate limit (429 + `Retry-After`).
4. Route regex match → handler.
5. `app._user(req)` verifies the session cookie and loads the user row. Missing/
   invalid session → 401 with a Persian message that tells the user to reopen the
   mini app.
6. Handler validates payload → service layer → `db.tx()` (IMMEDIATE transaction).
7. Response JSON includes Persian `error.message` on failures.

## Data model

```
users(id PK, telegram_user_id UNIQUE, username, first_name, last_name,
      language_code, theme CHECK(system|light|dark),
      display_currency CHECK(toman|rial), timezone,
      last_expense_category_id, last_income_category_id,
      created_at, updated_at)

categories(id PK, user_id FK→users ON DELETE CASCADE, name, type CHECK(expense|income),
           color, icon, archived 0|1, sort_order,
           UNIQUE(user_id, type, name))

transactions(id PK, user_id FK, category_id FK, type CHECK(expense|income),
             amount_rials INTEGER >0, tx_date TEXT 'YYYY-MM-DD' (Jalali),
             note, is_demo 0|1, demo_seed TEXT NULL,
             idempotency_key TEXT NULL, created_at, updated_at,
             UNIQUE(user_id, idempotency_key),
             UNIQUE(user_id, demo_seed)  -- demo rows dedupe)

demo_seeds(id PK, user_id FK, seed_key, anchor_ym, inserted)
```

Indexes: `(user_id, tx_date)`, `(user_id, category_id)`, `(user_id, is_demo)`, plus
the uniqueness constraints above.

## Invariants that must never regress

1. **Money is integer rials.** No floats anywhere in storage or math. `1 toman = 10 rials`.
   Non-divisible-by-10 rials are displayed with one tenth (e.g. `۱٬۲۳۴٬۵۶۷` ریال →
   `۱۲۳٬۴۵۶٫۷` تومان) and never rounded on save.
2. **Identity comes only from verified `initData`.** Client-provided `user_id` is ignored.
3. **Every SQL statement touching user data filters `user_id = ?`** and all values are
   parameterized. Cross-user IDs resolve to 404, not 403 (no existence leak).
4. **Defaults never silently choose income.** Quick add starts as expense with the
   last-used expense category; last-used is persisted only after a successful save.
5. **Saved state is shown only after DB commit.** The UI closes the sheet/toasts
   only after a 2xx; on failure the form survives and shows a Persian error.
6. **Idempotency keys** are client-generated per sheet opening; retries and double
   clicks return the same row (`created: false`) instead of duplicating.
7. **Demo data is opt-in, `is_demo`-marked, per-user, and replaceable** in a single
   transaction. Clearing deletes only that user's demo rows.
8. **No category hard-delete when used.** Used categories are archived so historical
   reports stay intact; deleting an unused category is allowed.
9. **Dates are Jalali `YYYY-MM-DD` strings**, validated against real month lengths
   and leap years (`jalali.parse_ymd` rejects impossible dates and non-ASCII digits).
10. **Loopback-only server.** `server.host` defaults to `127.0.0.1`; the tunnel is
    the only public path.

## Frontend rendering rules

- All DOM is built with `h()`/`s()` helpers in `scripts/lib/dom.js`. Attributes are
  allow-listed; children are text nodes (never `innerHTML` for user content).
  Function-valued `on*` props become `addEventListener` calls; inline handler
  strings are never set (CSP-safe).
- State lives in `scripts/lib/state.js` (user, categories, current month, last-used
  categories). Views re-render from state after API calls.
- No external resources: fonts are bundled (`frontend/assets/fonts`), icons are an
  inline SVG sprite in `index.html`.
