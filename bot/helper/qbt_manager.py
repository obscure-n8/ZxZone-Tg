"""On-demand qBittorrent-nox lifecycle manager for ZxZone.

* The daemon is started only when a torrent task needs it.
* Every task calls `acquire()` before use and `release()` when done/cancelled/failed.
* When the last task releases, the daemon is stopped after a short grace period
  (so back-to-back tasks don't thrash), leaving zero idle CPU/RAM.
"""
import asyncio
import os
import shutil
import tempfile
import time
from pathlib import Path

import qbittorrentapi

from bot import LOGGER

QBT_BINARY = os.environ.get("QBT_BINARY", "qbittorrent-nox")
QBT_PROFILE = os.environ.get("QBT_PROFILE", "/app/qbt_profile")
QBT_PORT = int(os.environ.get("QBT_PORT", "8090"))
IDLE_GRACE = 5  # seconds to wait before stopping after the last task releases


def _build_conf() -> str:
    """qBittorrent.conf (v4.2+ key names; legacy [Preferences] keys kept for older builds)."""
    return (
        "[LegalNotice]\nAccepted=true\n\n"
        "[BitTorrent]\n"
        "Session\\DHTEnabled=false\n"
        "Session\\PeXEnabled=false\n"
        "Session\\LSDEnabled=false\n"
        "Session\\Encryption=1\n"                      # 0=prefer, 1=require, 2=disable
        "Session\\MaxConnections=40\n"
        "Session\\MaxConnectionsPerTorrent=20\n"
        "Session\\GlobalMaxRatio=0\n"
        "Session\\MaxRatioAction=0\n\n"                # 0=pause
        "[Network]\nPortForwardingEnabled=false\n\n"   # UPnP/NAT-PMP off
        "[Preferences]\n"
        "WebUI\\Address=127.0.0.1\n"                   # keep loopback-only: auth is disabled below
        f"WebUI\\Port={QBT_PORT}\n"
        "WebUI\\LocalHostAuth=false\n"
        "WebUI\\CSRFProtection=false\n"
        "Bittorrent\\DHT=false\nBittorrent\\PeX=false\nBittorrent\\LSD=false\n"
        "Connection\\UPnP=false\nBittorrent\\Encryption=1\n"
    )


def _write_conf_sync() -> str:
    global QBT_PROFILE
    try:
        conf_dir = Path(QBT_PROFILE) / "qBittorrent" / "config"
        conf_dir.mkdir(parents=True, exist_ok=True)
    except OSError:  # non-root dyno where /app is not writable
        QBT_PROFILE = os.path.join(tempfile.gettempdir(), "qbt_profile")
        conf_dir = Path(QBT_PROFILE) / "qBittorrent" / "config"
        conf_dir.mkdir(parents=True, exist_ok=True)
    (conf_dir / "qBittorrent.conf").write_text(_build_conf(), encoding="utf-8")
    return QBT_PROFILE


async def write_qbt_conf() -> str:
    """Async wrapper; always rewritten before launch so settings can't drift."""
    return await asyncio.to_thread(_write_conf_sync)


class QbtManager:
    def __init__(self):
        self._lock = asyncio.Lock()
        self._users = 0
        self._proc = None
        self._client = None
        self._stop_task = None

    @property
    def client(self):
        return self._client

    async def acquire(self):
        async with self._lock:
            self._users += 1
            if self._stop_task:
                self._stop_task.cancel()
                self._stop_task = None
            try:
                if not await self._alive():
                    await self._start()
                return self._client
            except BaseException:
                self._users -= 1
                if self._users == 0:
                    await self._stop()
                raise

    async def release(self):
        async with self._lock:
            self._users = max(0, self._users - 1)
            if self._users == 0 and not self._stop_task:
                self._stop_task = asyncio.create_task(self._delayed_stop())

    async def _delayed_stop(self):
        try:
            await asyncio.sleep(IDLE_GRACE)
        except asyncio.CancelledError:
            return
        async with self._lock:
            if self._users == 0:
                await self._stop()
            self._stop_task = None

    async def _alive(self) -> bool:
        if not (self._proc and self._proc.returncode is None and self._client):
            return False
        try:
            await asyncio.to_thread(self._client.app_version)
            return True
        except Exception:
            return False

    async def _start(self):
        await self._stop()
        # Docker images may rename qbittorrent-nox to zx_worker; Colab/Linux
        # packages normally expose qbittorrent-nox. Resolve either executable.
        candidates = [QBT_BINARY, "qbittorrent-nox", "zx_worker"]
        binary = next((shutil.which(item) for item in candidates if item and shutil.which(item)), None)
        if not binary:
            raise RuntimeError(
                "qBittorrent executable not found. Install it with: "
                "apt-get install -y qbittorrent-nox"
            )
        profile = await write_qbt_conf()
        self._proc = await asyncio.create_subprocess_exec(
            binary,
            f"--profile={profile}",
            "--confirm-legal-notice",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        client = qbittorrentapi.Client(
            host="127.0.0.1", port=QBT_PORT, username="", password="",
            REQUESTS_ARGS={"timeout": 5},
        )
        deadline = time.monotonic() + 30
        last = None
        while time.monotonic() < deadline:
            if self._proc.returncode is not None:
                raise RuntimeError(f"qBittorrent executable {binary} exited during startup (code {self._proc.returncode})")
            try:
                await asyncio.to_thread(client.app_version)
                break
            except Exception as exc:
                last = exc
                await asyncio.sleep(1)
        else:
            await self._stop()
            raise RuntimeError(f"qBittorrent WebUI not ready on 127.0.0.1:{QBT_PORT}: {last}")
        # Enforce limits via API too, so a version with different conf key names can't ignore them.
        try:
            await asyncio.to_thread(
                client.app_set_preferences,
                {
                    "dht": False, "pex": False, "lsd": False, "upnp": False,
                    "encryption": 1, "max_connec": 40, "max_connec_per_torrent": 20,
                    "max_ratio_enabled": True, "max_ratio": 0, "max_ratio_act": 0,
                },
            )
        except Exception as exc:
            LOGGER.warning("qBittorrent preference enforcement failed: %s", exc)
        self._client = client
        LOGGER.info("qBittorrent started (binary=%s, profile=%s, port=%s)", binary, profile, QBT_PORT)

    async def _stop(self):
        self._client = None
        proc, self._proc = self._proc, None
        if proc and proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=10)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
            LOGGER.info("qBittorrent stopped (no active torrent tasks)")


QBT = QbtManager()
