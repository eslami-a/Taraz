# Security design

Taraz holds personal financial data on the user's own machine and is reachable only
through a temporary tunnel. The security work is therefore concentrated on four
things: **who the user is**, **that the user only sees their own data**, **safe
rendering of text**, and **not leaking the bot token or raw Telegram data**.

## Threat model (what we defend against)

| Threat | Defense |
|---|---|
| Forged identity (someone claims another Telegram user) | Server-side HMAC verification of Telegram `initData`; client-supplied IDs are ignored |
| Replay of an old login payload | `auth_date` freshness window (default 24 h) + future-date rejection |
| Session theft by page script | Session token in `HttpOnly` cookie; `sessionStorage` fallback exists but is never rendered into the page |
| CSRF from another website | `Origin`/`Referer` allow-list + `X-Taraz-Client: web` header + `SameSite=Lax` cookie |
| XSS via notes/category names | All user text stored as data and rendered through `textContent`/DOM nodes — never `innerHTML`; CSP without `unsafe-inline` for scripts |
| SQL injection | 100 % parameterized statements; no string-concatenated SQL with user input |
| Cross-user data access | Every statement filters `user_id = ?`; foreign IDs → `404` (no existence leak) |
| Token exfiltration | Token never sent to the frontend, never in URLs, masked in bot API error logs |
| Path traversal / static abuse | Static server allow-lists extensions and resolves inside `frontend/` only; `..` requests → 404 |
| Body-size DoS | Request bodies capped (256 KiB default) → `413` |
| Brute force / hammering | In-memory per-IP token buckets: auth 20/min, writes 60/min (plus a stricter per-user create limit) |
| Formula injection in exports | CSV cells starting with `= + - @ \t \r` are prefixed with `'` |
| Accidental exposure on the LAN | Server binds `127.0.0.1` only; the tunnel is the sole ingress |
| Webhook hijack by the poller | Documented loudly: polling deletes the bot webhook; use a dedicated bot |

## Telegram `initData` verification (`app/security/initdata.py`)

Official algorithm, implemented with `hmac`/`hashlib` only:

```
secret_key       = HMAC_SHA256(key="WebAppData", msg=bot_token)
data_check_string = "\n".join(f"{k}={v}" for k in sorted(fields if k != "hash"))
expected         = HMAC_SHA256(key=secret_key, msg=data_check_string).hex()
valid            ⇔ hmac.compare_digest(expected, received_hash)
```

Hardening beyond the documented flow:

- `hash` must be exactly 64 hex characters (validated with `bytes.fromhex`).
- **Duplicate keys** anywhere in the raw query string are rejected (`parse_qsl`
  keeps all pairs; we check a `seen` set before building the dict).
- Raw payload length capped at 8 KiB.
- `auth_date` must be digits, not more than 5 minutes in the future, and within
  `initdata_max_age_seconds` (default 86 400 s) in the past.
- `user.id` must be a positive integer ≤ 2^52; bot accounts are rejected.
- No log statement ever receives the raw value (enforced by
  `tests/backend/test_security_headers.py::test_no_token_or_initdata_logging`,
  which scans every logging call in `app/`).

Constant-time comparison is asserted by
`tests/backend/test_auth.py::test_hmac_constant_time_comparison_used`.

## Sessions (`app/security/session.py`)

Stateless signed tokens:

```
v1.<base64url(json payload)>.<hex HMAC-SHA256>
payload = {"uid": internal_id, "tg": telegram_id, "iat": ts, "exp": ts}
```

- Secret: random 48 bytes in `runtime/session.key` (mode 0600, created on first run,
  excluded from ZIPs, never printed). Deleting it simply invalidates sessions.
- TTL default 24 h (`security.session_ttl_hours`); verified on **every** request.
- Tampering with payload or signature → `401`; the UI then reopens the Mini App,
  which lands here with a fresh signed `initData`.
- After verification the server loads the user row and **re-checks** that the stored
  `telegram_user_id` matches the token claim (`unknown_user` otherwise).

## Transport & headers (`app/security/http_security.py`)

Applied to every response:

```
Content-Security-Policy: default-src 'self'; script-src 'self' https://telegram.org;
  style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self';
  connect-src 'self'; media-src 'self'; object-src 'none'; base-uri 'self';
  form-action 'none'; frame-src 'none'; worker-src 'none'; manifest-src 'self';
  frame-ancestors https://web.telegram.org https://*.telegram.org <tunnel origin>
X-Content-Type-Options: nosniff
Referrer-Policy: no-referrer
Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()
Cache-Control: no-store
```

- **No `X-Frame-Options`.** The app must be embeddable by Telegram Web; a restrictive
  `X-Frame-Options` (as some tunnels add) breaks Telegram Web entirely. This is
  asserted by a test.
- `frame-ancestors` lists `web.telegram.org`, `*.telegram.org`, and the current tunnel
  origin (set at runtime via `origin_guard.set_tunnel`). Loopback origins are allowed
  for local preview.
- `Secure` is added to the session cookie when the request arrived via the tunnel
  (HTTPS); it is omitted on plain-HTTP loopback so local demo works.

## Authorization rules

- Every data route is registered `needs_auth=True` except `GET /api/health`,
  `POST /api/auth`, `POST /api/auth/logout`.
- Service functions take `user_id` as a required argument and include it in every
  `WHERE`/`UPDATE`/`DELETE`.
- Joins always re-check ownership:
  `JOIN categories c ON c.id = t.category_id AND c.user_id = t.user_id`.
- Requested IDs belonging to another user surface as `404 not_found` (not `403`) so
  the API does not reveal whether the ID exists.
- `tests/backend/test_api_flows.py::test_cross_user_isolation` and
  `test_client_supplied_user_id_ignored` pin these behaviours.

## Text safety

- Notes and category names are length-limited (`lib/text.py`) and stored verbatim.
- The frontend builds DOM through `h()`/`s()` (`scripts/lib/dom.js`): attribute names
  are allow-listed, children become text nodes. Function-valued `on*` props are
  attached with `addEventListener`; inline handler strings are never set — which is
  both XSS-safe and CSP-safe.
- One rule worth remembering for future contributors: `h()` silently ignores any
  attribute outside the allow-list. Event handlers must be **functions** passed as
  `onclick: fn` etc.
- `tests/backend/test_api_flows.py::test_xss_payloads_stored_as_text_and_rendered_safely`
  and `test_sql_injection_harmless` pin storage behaviour; the E2E test renders
  Persian text only.

## Secrets handling

- The bot token can come from: interactive prompt (not echoed), `TARAZ_BOT_TOKEN`,
  or `config/secret.toml` (created 0600 when the user opts to persist it).
- `config/secret.toml`, `config/taraz.toml`, `runtime/`, `database/*.db`, backups and
  logs are excluded by `.gitignore` and by `scripts/package.py`.
- Bot API errors are sanitised with `_mask()` (the token is replaced with
  `[hidden]`) before logging.
- `tests/backend/test_auth.py::test_no_secret_leak_in_docs` and
  `test_security_headers.py::test_no_secrets_shipped` guard the shipped tree.
- There is **no** hardcoded token anywhere; `config/taraz.example.toml` is token-free
  and a test rejects token-shaped strings in it.

## Rate limiting

In-memory token buckets (`RateLimiter`, per key, 60 s sliding window):

- `POST /api/auth`: 20/min per client IP.
- All mutations: 60/min per client IP.
- `POST /api/transactions`: additionally 120/min per user id.

Buckets are pruned lazily and capped in count to bound memory.

## What is deliberately out of scope

- No HTTPS termination on the server itself (the tunnel provides TLS).
- No multi-instance deployment, no horizontal scaling, no external session store.
- No protection against a compromised **local machine** (the DB is a plain SQLite
  file; disk encryption is the user's OS-level responsibility).
- The tunnel provider sees traffic metadata by construction (it terminates TLS).
  That is inherent to any third-party tunnel and stated in the user guide.
