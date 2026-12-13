# Bot & tunnel

Taraz gets a public HTTPS URL with **nothing but SSH**: a reverse tunnel to
localhost.run, with an optional loopback bridge through a local HTTP proxy
(v2rayN). No ngrok account, no paid service, no DNS.

## Why the proxy bridge exists

`ssh` cannot use an HTTP(S) proxy for its TCP connection. v2rayN (mixed port
`127.0.0.1:10808`) speaks HTTP CONNECT. So the runner:

1. starts a tiny TCP server on loopback (`_BridgeServer`, `127.0.0.1:0`),
2. points `ssh -p <bridge_port>` at it,
3. for each incoming connection, the bridge sends
   `CONNECT localhost.run:22 HTTP/1.1` to the proxy, checks for `200`, then
   splices bytes in both directions (`select()` loop, 120 s idle keep-alive).

DNS for `localhost.run` is resolved **proxy-side**. The bridge listens only on
loopback and is not a general-purpose proxy.

When the proxy is disabled in config, the same bridge still works: OpenSSH simply
connects directly (the CONNECT step is what needs the proxy, so with
`proxy.enabled=false` the runner connects to the tunnel host directly).

## Tunnel lifecycle (`app/tunnel/runner.py`)

- State machine: `starting → up → (reconnecting → up)* / down / disabled`.
- SSH command (Windows-safe via `CREATE_NO_WINDOW`):
  `ssh -T -p <bridge> -l nokey -i tools/tunnel_key -o IdentitiesOnly=yes
   -o BatchMode=yes -o StrictHostKeyChecking=accept-new
   -o HostKeyAlias=localhost.run -o ServerAliveInterval=30 -o ServerAliveCountMax=3
   -R 80:127.0.0.1:<local_port> 127.0.0.1`
- A per-install ed25519 key is generated once at `tools/tunnel_key` (git-ignored,
  excluded from packaging).
- The public URL is parsed from SSH output with `tunnel.public_url_regex`
  (default `https://[a-z0-9-]+\.lhr\.life`), within `startup_timeout_seconds` (90 s).
- Reconnects: unlimited. Exponential backoff with jitter (2, 4, 8, 16, 32, then
  capped at 60 s); the counter resets after every successful session, so a flaky
  line reconnects forever instead of dying after a fixed number of tries.
- Client-side resets (`ConnectionResetError` / WinError 10054) are normal when a
  tunnel drops and are logged at DEBUG only — no traceback in the console.
- **Liveness probe:** every `tunnel.health_check_seconds` (default 90 s) the runner
  fetches its own `https://<tunnel>/api/health` *through the public URL* and
  requires `"app":"taraz"` in the response. This catches the nastiest failure:
  SSH stays connected while localhost.run drops the route, so users would get
  their "No tunnel here" page while the app still claimed the tunnel was up.
  A failed probe kills the SSH child and starts a normal reconnect.
  Each successful reconnect invokes `on_url(new_url)`, which updates the origin
  guard and refreshes the bot's chat menu button.
- If the tunnel never comes up, the app **keeps running locally** and says so
  clearly — it never fabricates a link.

`StrictHostKeyChecking=accept-new` is trust-on-first-use. The alias keeps the
known_hosts entry stable for the tunnel host. This is a deliberate trade-off for a
non-technical user; document it if you harden further.

## Bot (`app/bot/telegram_bot.py`)

Long polling with the Bot API over stdlib `urllib` (proxy URL supported via
`ProxyHandler`). Behaviours that matter:

| Behaviour | Consequence (also in the Persian guide) |
|---|---|
| `deleteWebhook` before polling | **The bot's existing webhook is removed.** Use a dedicated test bot, or re-set the webhook afterwards. |
| Only one poller | Running a second instance makes updates fight; the bot appears to ignore commands. |
| `/start` reply | Inline keyboard button whose `web_app.url` is the **current** tunnel URL; if the tunnel is not ready, replies «سرور هنوز آماده نیست…» instead of a dead link. |
| Chat menu button | Set to the current URL whenever the URL changes (`refresh_menu_button`). |
| No token in logs | API errors are sanitised with `_mask(text, token)`. |
| Update loop resilience | Exceptions per update are logged by class name and do not stop the loop; polling backs off `min(2·failures, 15)` s. |
| `allowed_updates: ["message"]` | Only messages are requested (no channel/callback noise). |

Sequence in `app/main.py`:

1. token from env/secret file/prompt (never persisted unless the user opted in),
2. DB ready, session secret loaded/created,
3. HTTP server on `127.0.0.1:0` (OS-assigned port), origin guard set for loopback,
4. tunnel started (only if a token exists), await URL up to ~105 s total,
5. bot started; `bot.refresh_menu_button()` whenever the URL appears/changes,
6. startup backup, console summary with the actual state, idle loop until Ctrl+C,
7. shutdown: stop bot, stop tunnel, final backup.

## Failure modes and what the user sees

| Situation | Console | Telegram |
|---|---|---|
| v2rayN off | «پراکسی 127.0.0.1:10808 پاسخ نمی‌دهد» + tunnel error with last SSH lines | — |
| SSH binary missing | Persian error telling where to install OpenSSH Client | — |
| Tunnel up, bot token wrong | «ربات شروع نشد» | Bot stays silent |
| Tunnel down after being up | `[!] Public tunnel is DOWN - old links no longer work.` | Old buttons stop working; menu button is reset to default |
| Provider drops the route (SSH alive) | `Public URL stopped answering through the tunnel; reconnecting.` | Same as above, detected within ~90 s |
| User opens an old link | — | They get localhost.run's English "No tunnel here" page (served by the provider, not us) |
| No token at all | local preview message | — |

## Operational cautions to keep documenting

- The tunnel URL is **temporary**; every restart changes it. After each restart,
  send `/start` again and test the new URL. Old message buttons are immutable —
  Telegram stores the URL inside the message — so they can never auto-heal.
- The PC and this process must stay running; sleeping laptops break the link.
- Free tunnels can be slow or unreachable from some networks. **No claim of
  universal reachability is made anywhere in this project.**
- Do not run two copies of Taraz (two pollers, two tunnels).
- Polling disables any previously configured webhook for that bot.

## Not covered by automated tests

The tunnel and bot are covered by unit-level logic only. Real `ssh`, a real
v2rayN, localhost.run service availability, and real Telegram clients were **not**
exercised in this environment (see `testing.md`). Treat the first run on Windows as
an integration test and keep the console output visible.
