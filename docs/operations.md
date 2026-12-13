# Operations: configuration, backups, packaging, limitations

## Configuration

Precedence (highest first):
1. `TARAZ_*` environment variables,
2. `config/taraz.toml` (copy of `config/taraz.example.toml`; optional — defaults work),
3. built-in defaults.

| Key (TOML → env) | Default | Meaning |
|---|---|---|
| `server.host` | `127.0.0.1` | Loopback only. Do not expose publicly. |
| `server.port` / `TARAZ_PORT` | `0` | `0` = OS-assigned free port. |
| `server.max_body_bytes` | 262144 | Request body cap (→ 413 above). |
| `proxy.enabled` / `TARAZ_PROXY_ENABLED` | `true` | Route the bot API + tunnel SSH through the local proxy. |
| `proxy.host`, `proxy.port` | `127.0.0.1`, `10808` | v2rayN mixed proxy. |
| `tunnel.enabled` / `TARAZ_TUNNEL_ENABLED` | `true` | localhost.run reverse tunnel. |
| `tunnel.service_host/port` | `localhost.run`, `22` | Tunnel SSH endpoint. |
| `tunnel.public_url_regex` | `https://[a-zA-Z0-9.-]+\.lhr\.life` | Parsed from SSH output. |
| `tunnel.startup_timeout_seconds` | 90 | How long to wait for a URL. |
| `tunnel.reconnect_attempts` | 3 | Legacy key, kept for compatibility; reconnects are now unlimited with backoff. |
| `tunnel.origin_suffixes` | `lhr.life` | Accepted tunnel host suffixes (origin guard + CSP). |
| `security.session_ttl_hours` | 24 | Session lifetime. |
| `security.initdata_max_age_seconds` | 86400 | `initData` freshness window. |
| `security.auth_rate_limit_per_minute` | 20 | Per-IP auth attempts. |
| `security.write_rate_limit_per_minute` | 60 | Per-IP mutations. |
| `ui.app_name`, `ui.version` | `تَراز`, `1.0.0` | Shown in health/about. |
| `TARAZ_BOT_TOKEN` | — | Bot token (also prompted interactively; or `config/secret.toml`). |
| `TARAZ_DEMO` | off | Enable local demo sign-in (loopback only). |
| `TARAZ_DB_PATH` | `database/taraz.db` | DB location override (tests use a temp DB). |

CLI flags (`app/main.py`): `--web-only`, `--demo`, `--port N`, `--no-tunnel`,
`--no-bot`, `--verbose`, `--save-token` (persist a pasted token to
`config/secret.toml`; **opt-in** — the default launch never writes the token).

**Console output is English ASCII on purpose.** Windows consoles use legacy code
pages (cp1252/cp437) where Persian is garbled and box-drawing characters raise
`UnicodeEncodeError`; `main()` hardens the streams with `errors="replace"` and a
test forbids non-ASCII on console-facing lines. Persian exists only in the app UI,
the HTTP error bodies, and the Telegram bot replies.

`--web-only` disables tunnel and bot (and therefore demo is not forced);
`--demo` sets demo mode without changing bot/tunnel defaults; launching without a
token automatically falls back to local-preview mode with demo on and the tunnel off.

## Data & backup

- Single SQLite file `database/taraz.db` in WAL mode (`-wal`, `-shm` side files).
- **Never copy the live `.db` file**; WAL data may be unflushed.
- Consistent backups use SQLite’s backup API:
  - `app/services/backup.py::create_backup` (also `VACUUM INTO` in `scripts/backup.ps1`),
  - triggered automatically at startup and on clean shutdown,
  - stored as `database/backups/taraz-backup-YYYYMMDD-HHMMSS.db`, the newest 10 are kept (older pruned),
  - manual: `scripts\backup.ps1` on Windows.
- Restore: stop the app, replace `taraz.db` (move aside `-wal`/`-shm`), start again.
  Full steps in `database/README.md`.
- Moving the project folder copies the data; a fresh extraction without `database/`
  starts empty (documented in the user guide).

## Packaging (`scripts/package.py`)

Creates `Taraz-<YYYYMMDD>.zip` **in the project root** (not `dist/` — Arena and some
other tooling silently drop `dist/`, so the file would vanish from the workspace), with:

- **Included:** `app/`, `frontend/` (incl. bundled fonts), `database/migrations/`,
  `database/README.md`, `docs/`, `tests/`, `config/taraz.example.toml`, `scripts/`
  (`bootstrap.ps1`, `backup.ps1`, `package.py`), `START.bat`, `requirements.txt`
  (stdlib-only note), `README.md`.
- **Excluded:** `database/*.db`, `database/backups/`, `runtime/` (incl.
  `session.key`), `config/secret.toml`, `config/taraz.toml`, `logs/`, `tools/`,
  `dist/` itself, `__pycache__`, `.venv`/`venv`, `node_modules`, `.pytest_cache`,
  `.mypy_cache`, `.ruff_cache`, `.git`, `*.zip`, `*.pyc`. Stale `Taraz-*.zip`
  archives in the root are deleted so exactly one fresh archive exists.
- The packager is covered by `test_no_secrets_shipped`, which requires those
  exclusion fragments to exist in the script.

After extraction the app creates at first launch: `database/`, `database/backups/`,
`runtime/session.key` (0600), `logs/`, and the SQLite DB + WAL files.

## Runtime files created on first launch

| Path | Purpose |
|---|---|
| `database/taraz.db` (+`-wal`, `-shm`) | Data |
| `database/backups/*.db` | Backups |
| `runtime/session.key` | Session signing secret (0600) |
| `logs/taraz.log`, `logs/access.log` | Rotating logs (token/initData never logged) |
| `tools/tunnel_key` (+ `.pub`) | ed25519 key for the SSH tunnel (git-ignored) |

## Known limitations (state these to users)

1. **Windows not executed**: launcher/bootstrap/backup scripts target Windows but
   were not run on a real Windows machine in this environment.
2. **Telegram not tested live**: `initData` is generated/signed in tests with the
   official algorithm, but no real bot/client round-trip was performed.
3. **Tunnel/proxy not tested live**: localhost.run availability and v2rayN are
   user-environment dependencies; no uptime or reachability guarantee.
4. **Temporary URL**: each run yields a new URL; users must `/start` again. A
   previously configured webhook is removed by polling.
5. **Single machine, single process**: no multi-instance/cluster mode; only one
   poller may run.
6. **No password reset / account recovery**: identity is Telegram-only; losing
   access to the Telegram account means the local data stays but cannot be linked.
7. **Free-tunnel quality**: latency, sleep/suspend of the PC, and network filters
   can break the mini app; all documented in the user guide.
8. **Deliberately absent**: AI features, recurring transactions, budgets, bank
   sync, multi-wallet, cloud sync, team ledgers (future work in the spec only).

## Health & diagnostics

`GET /api/health` returns DB integrity (`ok`), whether a bot token is configured,
current tunnel URL/state, `demo_mode`, server time and uptime — everything a support
session needs without exposing user data. Console output at startup reports the
local URL, tunnel state, bot status, and the backup directory.
