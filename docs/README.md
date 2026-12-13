# Taraz — Developer Handoff (English)

Taraz (تَراز, "balance") is a Persian, RTL-first **Telegram Mini App** for personal
finance: a fast expense logger with Jalali-calendar monthly reports, integer-rial
money math, opt-in demo data, CSV export, and strict per-user isolation.

This folder is the engineer-facing documentation. The end-user guide is the
Persian `README.md` at the project root.

## Document index

| File | Contents |
|---|---|
| [`architecture.md`](architecture.md) | Module map, request lifecycle, data model, invariants |
| [`api.md`](api.md) | HTTP API reference: auth, endpoints, error format, status codes |
| [`security.md`](security.md) | Threat model, initData verification, sessions, headers, CSRF, limits |
| [`frontend.md`](frontend.md) | Frontend module layout, rendering rules, quick-add flow, theming |
| [`bot-and-tunnel.md`](bot-and-tunnel.md) | Telegram bot lifecycle, localhost.run tunnel + proxy bridge, operational caveats |
| [`testing.md`](testing.md) | Test suites, how to run them, what is covered, what is NOT |
| [`operations.md`](operations.md) | Config reference, env vars, backups/restore, packaging, known limitations |

## Quick start (developer)

```bash
# No third-party dependencies — Python 3.11+ stdlib only.
python3 -m app.main --demo          # local demo sign-in, no Telegram/tunnel
python3 -m app.main --web-only      # HTTP only, no bot, no tunnel
python3 -m app.main                  # asks for a bot token, runs tunnel + polling bot

# Tests
python3 -m pytest tests/backend -q                          # 84 tests
node --test tests/frontend/                                  # 17 tests
python3 -m pytest tests/e2e -q                               # 11 Playwright tests
python3 scripts/package.py                                   # Taraz-<date>.zip in the project root
```

## Status snapshot (verified in the development environment)

- **Backend:** 84/84 pytest tests green (`tests/backend`).
- **Frontend logic:** 17/17 node tests green (`tests/frontend`).
- **Browser E2E:** 11/11 Playwright tests green (`tests/e2e`, Chromium, 390×844).
- **Not exercised:** real Windows, real Telegram clients, a live localhost.run
  tunnel / v2rayN proxy, non-Chromium browsers. See [`testing.md`](testing.md).

## Non-goals / guardrails (from the product spec)

- No AI calls, no chat UI, no API-key prompts (the `app/ai/` package is an empty,
  disabled boundary).
- No third-party CDN/font/tracker at runtime. All assets bundled; the only
  external script is the Telegram WebApp bridge (`https://telegram.org/js/telegram-web-app.js`).
- One SQLite file under `database/`; no cloud sync, no network storage.
- Never trust `initDataUnsafe` or client-supplied user IDs — identity comes only
  from the server-verified `initData` signature.
