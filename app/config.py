"""Runtime configuration for Taraz.

Precedence (highest first):
1. Environment variables (``TARAZ_*``) — handy for tests and power users.
2. ``config/taraz.toml`` — local, git-ignored, created from the example on demand.
3. Built-in defaults.

The Telegram bot token is **never** part of the distributed project. It can be
supplied at runtime (interactive prompt), via ``TARAZ_BOT_TOKEN``, or via
``config/secret.toml`` (git-ignored). It is never sent to the frontend.
"""

from __future__ import annotations

import os
import re
try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # Python 3.9 / 3.10 on Windows: no tomllib in stdlib
    from app import _toml_fallback as tomllib  # type: ignore[no-redef]
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "taraz.toml"
SECRET_CONFIG_PATH = PROJECT_ROOT / "config" / "secret.toml"

BOT_TOKEN_RE = re.compile(r"^\d{5,20}:[A-Za-z0-9_-]{25,64}$")


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class ServerConfig:
    host: str = "127.0.0.1"  # loopback only; the tunnel exposes it
    port: int = 0  # 0 = pick a free port automatically
    max_body_bytes: int = 256 * 1024
    static_max_bytes: int = 4 * 1024 * 1024


@dataclass(frozen=True)
class ProxyConfig:
    enabled: bool = True
    host: str = "127.0.0.1"
    port: int = 10808

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"


@dataclass(frozen=True)
class TunnelConfig:
    enabled: bool = True
    service_host: str = "localhost.run"
    service_port: int = 22
    ssh_user: str = "nokey"
    host_key_alias: str = "localhost.run"
    public_url_regex: str = r"https://[a-zA-Z0-9.-]+\.lhr\.life"
    startup_timeout_seconds: int = 90
    reconnect_attempts: int = 3
    health_check_seconds: int = 90  # probe our own public URL through the tunnel
    origin_suffixes: tuple[str, ...] = ("lhr.life",)


@dataclass(frozen=True)
class SecurityConfig:
    session_ttl_hours: int = 24
    initdata_max_age_seconds: int = 24 * 60 * 60
    auth_rate_limit_per_minute: int = 20
    write_rate_limit_per_minute: int = 60
    extra_frame_ancestors: tuple[str, ...] = ()


@dataclass(frozen=True)
class UIConfig:
    app_name: str = "تَراز"
    version: str = "1.0.0"


@dataclass(frozen=True)
class Config:
    root: Path = PROJECT_ROOT
    server: ServerConfig = field(default_factory=ServerConfig)
    proxy: ProxyConfig = field(default_factory=ProxyConfig)
    tunnel: TunnelConfig = field(default_factory=TunnelConfig)
    security: SecurityConfig = field(default_factory=SecurityConfig)
    ui: UIConfig = field(default_factory=UIConfig)
    db_path: Path = PROJECT_ROOT / "database" / "taraz.db"
    log_dir: Path = PROJECT_ROOT / "logs"
    backup_dir: Path = PROJECT_ROOT / "database" / "backups"
    demo_mode: bool = False
    bot_token: str | None = field(default=None, repr=False)

    # ------------------------------------------------------------------ paths
    @property
    def frontend_dir(self) -> Path:
        return self.root / "frontend"

    @property
    def migrations_dir(self) -> Path:
        return self.root / "database" / "migrations"


def _as_bool(value: str | bool | None, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env(name: str) -> str | None:
    v = os.environ.get(name)
    return v if v not in (None, "") else None


def load_config(config_path: Path | None = None) -> Config:
    """Load configuration; never raises on a missing file (defaults apply)."""
    path = config_path or DEFAULT_CONFIG_PATH
    data: dict = {}
    if path.exists():
        try:
            with open(path, "rb") as fh:
                data = tomllib.load(fh)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ConfigError(f"خواندن فایل تنظیمات ناموفق بود: {exc}") from exc

    srv = data.get("server", {})
    prx = data.get("proxy", {})
    tun = data.get("tunnel", {})
    sec = data.get("security", {})
    ui = data.get("ui", {})
    paths = data.get("paths", {})

    default_port = int(srv.get("port", 0))
    env_port = _env("TARAZ_PORT")
    if env_port is not None:
        default_port = int(env_port)

    try:
        server = ServerConfig(
            host=str(srv.get("host", "127.0.0.1")),
            port=default_port,
            max_body_bytes=int(srv.get("max_body_bytes", 256 * 1024)),
            static_max_bytes=int(srv.get("static_max_bytes", 4 * 1024 * 1024)),
        )
        proxy = ProxyConfig(
            enabled=_as_bool(_env("TARAZ_PROXY_ENABLED"), bool(prx.get("enabled", True))),
            host=str(prx.get("host", "127.0.0.1")),
            port=int(prx.get("port", 10808)),
        )
        tunnel = TunnelConfig(
            enabled=_as_bool(_env("TARAZ_TUNNEL_ENABLED"), bool(tun.get("enabled", True))),
            service_host=str(tun.get("service_host", "localhost.run")),
            service_port=int(tun.get("service_port", 22)),
            ssh_user=str(tun.get("ssh_user", "nokey")),
            host_key_alias=str(tun.get("host_key_alias", "localhost.run")),
            public_url_regex=str(tun.get("public_url_regex", r"https://[a-zA-Z0-9.-]+\.lhr\.life")),
            startup_timeout_seconds=int(tun.get("startup_timeout_seconds", 90)),
            reconnect_attempts=int(tun.get("reconnect_attempts", 3)),
            health_check_seconds=int(tun.get("health_check_seconds", 90)),
            origin_suffixes=tuple(tun.get("origin_suffixes", ["lhr.life"])),
        )
        security = SecurityConfig(
            session_ttl_hours=int(sec.get("session_ttl_hours", 24)),
            initdata_max_age_seconds=int(sec.get("initdata_max_age_seconds", 86400)),
            auth_rate_limit_per_minute=int(sec.get("auth_rate_limit_per_minute", 20)),
            write_rate_limit_per_minute=int(sec.get("write_rate_limit_per_minute", 60)),
            extra_frame_ancestors=tuple(sec.get("extra_frame_ancestors", [])),
        )
        ui_cfg = UIConfig(
            app_name=str(ui.get("app_name", "تَراز")),
            version=str(ui.get("version", "1.0.0")),
        )
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"مقدار نامعتبر در فایل تنظیمات: {exc}") from exc

    root = PROJECT_ROOT
    db_path = Path(_env("TARAZ_DB_PATH") or paths.get("database", str(root / "database" / "taraz.db")))
    if not db_path.is_absolute():
        db_path = root / db_path
    log_dir = Path(paths.get("logs", str(root / "logs")))
    if not log_dir.is_absolute():
        log_dir = root / log_dir
    backup_dir = pathlib_backup = Path(paths.get("backups", str(root / "database" / "backups")))
    if not backup_dir.is_absolute():
        backup_dir = root / backup_dir
    del pathlib_backup

    token = _env("TARAZ_BOT_TOKEN") or _token_from_secret_file()
    demo = _as_bool(_env("TARAZ_DEMO"), False)

    return Config(
        root=root,
        server=server,
        proxy=proxy,
        tunnel=tunnel,
        security=security,
        ui=ui_cfg,
        db_path=db_path,
        log_dir=log_dir,
        backup_dir=backup_dir,
        demo_mode=demo,
        bot_token=token,
    )


def _token_from_secret_file() -> str | None:
    if not SECRET_CONFIG_PATH.exists():
        return None
    try:
        with open(SECRET_CONFIG_PATH, "rb") as fh:
            data = tomllib.load(fh)
        token = str(data.get("bot_token", "")).strip()
        return token or None
    except (OSError, tomllib.TOMLDecodeError):
        return None


def validate_bot_token(token: str) -> bool:
    return bool(BOT_TOKEN_RE.match(token or ""))


CONFIG_EXAMPLE = """\
# Taraz — نمونه تنظیمات (این فایل را به taraz.toml کپی کنید و در صورت نیاز تغییر دهید)
# فایل taraz.toml و secret.toml هرگز نباید توزیع شوند.

[server]
host = "127.0.0.1"      # فقط لوکال؛ تونل آن را به بیرون وصل می‌کند
port = 0                # 0 یعنی انتخاب خودکار پورت آزاد

[proxy]
enabled = true
host = "127.0.0.1"
port = 10808            # پورت mixed proxy در v2rayN

[tunnel]
enabled = true
service_host = "localhost.run"
service_port = 22
ssh_user = "nokey"
host_key_alias = "localhost.run"

[security]
session_ttl_hours = 24
initdata_max_age_seconds = 86400

[ui]
app_name = "تَراز"
version = "1.0.0"
"""
