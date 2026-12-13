# Testing

Three independent suites. All are green in the development environment (Linux,
Python 3.13, Node 20+, Chromium via Playwright). Exact last-run numbers:

| Suite | Command | Tests | Result |
|---|---|---|---|
| Backend | `python3 -m pytest tests/backend -q` | 91 | **91 passed** |
| Frontend logic | `node --test tests/frontend/` | 17 | **17 passed** |
| Browser E2E | `python3 -m pytest tests/e2e -q` | 11 | **11 passed** |

(Backend count went from 84 → 85 when the tunnel direct-mode test was added; if you
see 84 in older notes, that note predates it.)

## Backend — `tests/backend/`

Fixtures in `tests/conftest.py` spin a real `ThreadingHTTPServer` on
`127.0.0.1:0` against a temp SQLite DB, with `session` HMAC and a fake bot token.
`TestClient` logs in by signing real `initData` payloads (`sign_init_data`).

| File | Count | Focus |
|---|---|---|
| `test_calendar_money.py` | 28 | Jalali conversions (9 known pairs), 20-year daily round-trip, leap years & month lengths, impossible dates, month navigation, weekday index; integer money parsing (Persian/Arabic/Latin digits, separators, rejections), toman↔rial exactness, non-divisible-by-10 display, max amount boundary |
| `test_auth.py` | 16 | Valid/tampered/wrong-token/duplicate-key/stale/future/bad-hash `initData`, identity only from signature, session issue/verify/tamper/expiry/wrong-secret, no raw-secret logging, `compare_digest` usage |
| `test_api_flows.py` | 29 | Fast path `۲۵۰٬۰۰۰` → 2 500 000 rials; digit variants; persistence across a fresh `Database`; cross-user isolation; spoofed `user_id` ignored; auth gate; CSRF header & origin rules; idempotent retries; Persian validation messages with nothing saved; CRUD + report reconciliation; search/filters; month boundaries; demo seed/idempotency/clear/isolation/year boundary/leap Esfand; CSV BOM + formula injection; XSS/SQLi harmlessness; amount limits; note limits; currency setting; category archive rules; default-category & last-used behaviour; auth rate limiting |
| `test_security_headers.py` | 12 | CSP + `frame-ancestors`, no `X-Frame-Options`, tunnel origin handling, loopback-only bind, path traversal → 404, 300 KiB body → 413, static allow-list, no external CDNs in the frontend, no logging of raw `initData`/token, cookie flags, `database/README.md` present, no shipped secrets (`.gitignore` + packager policy), tunnel bridge direct mode when the proxy is disabled |

## Frontend logic — `tests/frontend/`

`node --test` with the built-in test runner; imports the real ES modules from
`frontend/scripts/lib`.

- `fmt.test.mjs` (17 tests): `toFa`, `toLatin`, `groupFa`, `money` (toman/rial,
  exact tenths), `parseAmountToRials` including `allowTenth`, `rialsToInput`,
  Persian date formatting, percentages, and the Jalali helpers (leap calendar,
  month length, addMonths across year boundaries, weekday index).

## Browser E2E — `tests/e2e/`

Playwright/Chromium, viewport 390×844 (mobile), against a live server with
`--demo`-style loopback auth. `_login` is idempotent (clears storage first).
Because CSP forbids `eval`, polling uses `page.evaluate` loops instead of
`wait_for_function`.

| Test | What it proves |
|---|---|
| `test_fast_path_from_dashboard` | Hero → sheet → type `۲۵۰٬۰۰۰` → Enter → row appears with «۲۵۰٬۰۰۰»; focus lands on the amount field |
| `test_invalid_amount_does_not_save` | Bad input shows an inline Persian error, no row/toast, totals unchanged after reload |
| `test_reload_persists` | Saved row counts survive a full reload |
| `test_demo_seed_and_clear_flow` | Settings → seed (confirm dialog) → status shows «تراکنش نمونه»; reports show «آزمایشی» banner and previous month has data; clear → status «وجود ندارد» |
| `test_edit_and_delete_transaction` | Create with note, open details, edit amount → row shows `۹۹٬۰۰۰`, delete with confirm → gone |
| `test_search_and_filters_ui` | Search narrows the list; type filter chips work |
| `test_csv_download` | Export downloads a UTF-8 BOM CSV |
| `test_theme_toggle` | Theme segmented control flips `data-theme` |
| `test_touch_targets` | Primary buttons ≥ 44 px |
| `test_rtl_and_accessibility` | `dir=rtl`, Persian digits on screen, aria labels on key buttons |
| `test_focus_visible_styling` | Keyboard focus ring present on primary actions |

Run: `python3 -m playwright install chromium` once, then `python3 -m pytest tests/e2e -q`.

## Bugs these tests caught (keep them in mind)

1. `h()` silently dropped function `onclick` props (attribute allow-list) → buttons
   did nothing **and** CSP made it silent. Fixed in `lib/dom.js`; demo seed and
   month navigation were affected.
2. Edit sheet read `txn.category_id`, but API rows carry a nested `category`
   object → save was blocked with «یک دسته انتخاب کنید». Fixed in `quickadd.js`.
3. Quick add relied on autofocus of a <button>; refocus now happens unconditionally
   on open.
4. Enter inside the note editor did not submit; the sheet now saves on Enter from
   any non-button/summary field.
5. Tunnel bridge always used the proxy even with `proxy.enabled=false`; now has a
   direct mode with a regression test.

## What is NOT tested (be honest about this)

- **Real Windows**: `START.bat`, `build/bootstrap.ps1`, `scripts/backup.ps1` were
  written for Windows but executed only in a Linux sandbox (syntax/logic review).
- **Real Telegram**: no bot, no real `initData` from Telegram servers, no Telegram
  Web/desktop rendering. `initData` is signed with the same algorithm in tests.
- **Real tunnel**: no live localhost.run SSH session, no v2rayN proxy. Only the
  bridge logic and URL-parsing paths are covered.
- **Other browsers** (Firefox/Safari), real phones, screen readers.
- **Load/multi-user concurrency** beyond thread-level isolation checks.
- Concurrency races beyond SQLite's serialization (no stress tests).

If you extend the app, the fastest safety net is: run all three suites, then use
`--demo` in a browser, then test one real `/start` round-trip in Telegram.
