"""Temporary public HTTPS tunnel via localhost.run over SSH.

Retains the approach proven in the starter package (and its
``LOCAL_INFRASTRUCTURE_GUIDE``):

1. SSH cannot use the v2rayN mixed proxy by itself, so a small **loopback**
   TCP bridge accepts the SSH client's connections and makes an HTTP CONNECT
   request to the proxy for ``localhost.run:22``. DNS is resolved proxy-side.
2. OpenSSH reverse-forwards remote port 80 to the local HTTP server:
   ``ssh -R 80:127.0.0.1:<port>``.
3. The public ``https://*.lhr.life`` URL is parsed from SSH output.

Differences from the starter (deliberate hardening):
* Proxy host/port, tunnel host and URL regex are configurable.
* Health checks with bounded automatic reconnects; the app can keep running
  without Telegram if the tunnel dies (clear console state).
* Only loopback listeners are created; the bridge is not a general proxy.
"""

from __future__ import annotations

import logging
import queue
import re
import select
import shutil
import socket
import socketserver
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from app.config import Config

log = logging.getLogger("taraz.tunnel")


class TunnelError(RuntimeError):
    pass


class _ProxyBridge(socketserver.BaseRequestHandler):
    """Accepts a local TCP connection, CONNECTs through the HTTP proxy, splices."""

    def handle(self) -> None:  # noqa: C901 - straightforward command parse
        cfg: Config = self.server.taraz_config  # type: ignore[attr-defined]
        target = f"{cfg.tunnel.service_host}:{cfg.tunnel.service_port}"
        if not cfg.proxy.enabled:
            # No proxy: the bridge is a plain pass-through to the tunnel service.
            try:
                remote = socket.create_connection(
                    (cfg.tunnel.service_host, cfg.tunnel.service_port), timeout=15
                )
            except OSError as exc:
                log.warning("Tunnel service unreachable (direct): %s", type(exc).__name__)
                self.request.close()
                return
            remote.settimeout(None)
            try:
                while True:
                    ready, _, _ = select.select([remote, self.request], [], [], 120)
                    if not ready:
                        continue
                    for source in ready:
                        data = source.recv(65536)
                        if not data:
                            return
                        (self.request if source is remote else remote).sendall(data)
            except OSError:
                return
            finally:
                try:
                    remote.close()
                except OSError:
                    pass
            return
        proxy_host, proxy_port = cfg.proxy.host, cfg.proxy.port
        try:
            remote = socket.create_connection((proxy_host, proxy_port), timeout=15)
        except OSError as exc:
            log.warning("Proxy unreachable during bridge handshake: %s", type(exc).__name__)
            self.request.close()
            return
        try:
            request = (
                f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n"
            ).encode("ascii")
            remote.sendall(request)
            header = b""
            while b"\r\n\r\n" not in header and len(header) < 16384:
                chunk = remote.recv(1)
                if not chunk:
                    return
                header += chunk
            status_line = header.split(b"\r\n", 1)[0]
            if b" 200 " not in status_line:
                log.warning("Proxy CONNECT to tunnel service failed (status %s)",
                            status_line.decode("latin-1", "replace")[:80])
                return
            remote.settimeout(None)
            while True:
                ready, _, _ = select.select([remote, self.request], [], [], 120)
                if not ready:
                    continue  # keep alive; OpenSSH sends keepalives
                for source in ready:
                    data = source.recv(65536)
                    if not data:
                        return
                    (self.request if source is remote else remote).sendall(data)
        except OSError:
            return
        finally:
            try:
                remote.close()
            except OSError:
                pass


class _BridgeServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def _find_ssh() -> tuple[str, str]:
    ssh = shutil.which("ssh")
    keygen = shutil.which("ssh-keygen")
    if not ssh or not keygen:
        raise TunnelError(
            "OpenSSH was not found. On Windows: Settings > Apps > Optional features > "
            "add 'OpenSSH Client', then run START.bat again."
        )
    return ssh, keygen


def _ensure_key(keygen: str, key_path: Path) -> None:
    if key_path.exists():
        return
    key_path.parent.mkdir(parents=True, exist_ok=True)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(
        [keygen, "-q", "-t", "ed25519", "-N", "", "-f", str(key_path)],
        check=True,
        creationflags=flags,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    log.info("Generated tunnel SSH key at tools/tunnel_key (git-ignored)")


class TunnelRunner:
    """Owns the bridge, the SSH child process and the public URL lifecycle."""

    def __init__(self, config: Config, local_port: int,
                 on_url: Callable[[str], None] | None = None,
                 on_down: Callable[[], None] | None = None) -> None:
        self.config = config
        self.local_port = local_port
        self.on_url = on_url
        self.on_down = on_down
        self.url: str | None = None
        self.state = "starting"  # starting | up | reconnecting | down | disabled
        self._bridge: _BridgeServer | None = None
        self._bridge_port: int = 0
        self._proc: subprocess.Popen[str] | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------ public
    def start(self) -> None:
        if not self.config.tunnel.enabled:
            self.state = "disabled"
            log.info("Tunnel disabled by configuration; live preview only.")
            return
        self._thread = threading.Thread(target=self._run_forever, name="taraz-tunnel",
                                        daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._terminate_proc()
        if self._bridge:
            try:
                self._bridge.shutdown()
                self._bridge.server_close()
            except OSError:
                pass
            self._bridge = None

    # --------------------------------------------------------------- internals
    def _backoff(self, failures: int) -> float:
        """Exponential backoff with jitter: 2, 4, 8, 16, 32, then 60s.

        Each *failure* doubles the wait; a successful session resets the counter,
        so a flaky line reconnects forever instead of giving up after a fixed
        number of tries. Jitter keeps a retry from landing in lockstep with a
        provider's own reconnect timer.
        """
        import random

        base = min(60.0, 2.0 ** min(failures, 6))
        return base * (0.7 + random.random() * 0.6)

    def _run_forever(self) -> None:
        # `failures` counts *consecutive* failed attempts only. It is reset after
        # every successful connection, so "3 reconnects per session" never became
        # a hard lifetime limit (the old code stopped for good after 3 drops —
        # exactly what a one-second internet flicker used to trigger).
        failures = 0
        sessions = 0
        while not self._stop.is_set():
            try:
                url = self._open_once()
                failures = 0
                sessions += 1
                self.url = url
                self.state = "up"
                log.info("Public tunnel is up (host %s, session %s)",
                         _safe_host(url), sessions)
                if self.on_url:
                    self.on_url(url)
                self._wait_until_dead()
                if self._stop.is_set():
                    break
                # The public URL died with the connection: forget it immediately so
                # the bot never hands out a dead link ("No tunnel here" page).
                self.url = None
                if self.on_down:
                    try:
                        self.on_down()
                    except Exception as exc:  # noqa: BLE001
                        log.warning("Tunnel down callback failed: %s", type(exc).__name__)
                failures += 1
                wait = self._backoff(failures)
                self.state = "reconnecting"
                log.warning("Tunnel connection ended; reconnecting in %.0fs …", wait)
                self._stop.wait(wait)
            except TunnelError as exc:
                failures += 1
                self.state = "down"
                log.error("Tunnel error: %s", exc)
                wait = self._backoff(failures)
                log.warning("Retrying the tunnel in %.0fs …", wait)
                self._stop.wait(wait)
            except Exception as exc:  # noqa: BLE001 - keep the app alive
                failures += 1
                self.state = "down"
                log.error("Tunnel unexpected error: %s", type(exc).__name__)
                self._stop.wait(self._backoff(failures))
        self.state = "disabled" if self._stop.is_set() else "down"

    def _open_once(self) -> str:
        ssh, keygen = _find_ssh()
        key_path = self.config.root / "tools" / "tunnel_key"
        _ensure_key(keygen, key_path)

        if self._bridge is None:
            bridge = _BridgeServer(("127.0.0.1", 0), _ProxyBridge)
            bridge.taraz_config = self.config  # type: ignore[attr-defined]
            threading.Thread(target=bridge.serve_forever, daemon=True,
                             name="taraz-bridge").start()
            self._bridge = bridge
            self._bridge_port = bridge.server_address[1]

        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        args = [
            ssh, "-T",
            "-p", str(self._bridge_port),
            "-l", self.config.tunnel.ssh_user,
            "-i", str(key_path),
            "-o", "IdentitiesOnly=yes",
            "-o", "BatchMode=yes",
            "-o", "StrictHostKeyChecking=accept-new",  # TOFU, documented
            "-o", f"HostKeyAlias={self.config.tunnel.host_key_alias}",
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=3",
            "-R", f"80:127.0.0.1:{self.local_port}",
            "127.0.0.1",
        ]
        log.info("Opening SSH tunnel via proxy %s:%s …",
                 self.config.proxy.host, self.config.proxy.port)
        self._proc = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=flags,
        )
        lines: queue.Queue[str] = queue.Queue()

        def _reader() -> None:
            assert self._proc and self._proc.stdout
            for line in self._proc.stdout:
                lines.put(line)

        threading.Thread(target=_reader, daemon=True, name="taraz-ssh-reader").start()
        pattern = re.compile(self.config.tunnel.public_url_regex)
        deadline = time.time() + self.config.tunnel.startup_timeout_seconds
        recent: list[str] = []
        while time.time() < deadline:
            if self._proc.poll() is not None and lines.empty():
                break
            try:
                line = lines.get(timeout=1)
            except queue.Empty:
                continue
            text = line.strip()
            if text:
                recent.append(text)
                recent = recent[-6:]
            match = pattern.search(text)
            if match:
                return match.group(0)
        self._terminate_proc()
        details = " | ".join(recent[-3:])
        raise TunnelError(
            "Tunnel connection failed. Make sure v2rayN is running on port "
            f"{self.config.proxy.port} and can reach {self.config.tunnel.service_host}:22."
            + (f" Details: {details[:160]}" if details else "")
        )

    def _wait_until_dead(self) -> None:
        """Block until SSH exits OR the public URL stops serving us.

        SSH can stay connected while the tunnel provider drops the route (their
        session expired, their host restarted). The user then sees localhost.run's
        "No tunnel here" page while our state still says "up". So we probe our own
        public URL every ``health_check_seconds``.
        """
        import urllib.error
        import urllib.request

        interval = max(15, int(self.config.tunnel.health_check_seconds))
        deadline = time.time() + interval
        while not self._stop.is_set():
            if self._proc is None:
                return
            try:
                code = self._proc.wait(timeout=2)
                log.info("SSH exited with code %s", code)
                return
            except subprocess.TimeoutExpired:
                pass
            if time.time() < deadline or not self.url:
                continue
            deadline = time.time() + interval
            if not self._public_health_ok(self.url):
                log.warning("Public URL stopped answering through the tunnel; reconnecting.")
                self._terminate_proc()
                return

    @staticmethod
    def _public_health_ok(url: str) -> bool:
        """True when our own app answers /api/health through the public URL."""
        import urllib.error
        import urllib.request

        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            req = urllib.request.Request(url.rstrip("/") + "/api/health",
                                         headers={"Cache-Control": "no-store"})
            with opener.open(req, timeout=20) as resp:
                body = resp.read(4096)
                return resp.status == 200 and b'"app":"taraz"' in body.replace(b" ", b"")
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def _terminate_proc(self) -> None:
        proc = self._proc
        self._proc = None
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except (subprocess.TimeoutExpired, OSError):
                try:
                    proc.kill()
                except OSError:
                    pass


def _safe_host(url: str) -> str:
    m = re.match(r"^https://([^/]+)", url)
    return m.group(1) if m else "?"
