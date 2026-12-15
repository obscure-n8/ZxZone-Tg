"""Runtime package and executable version detection for status displays."""
import importlib.metadata
import re
import shutil
import subprocess
import sys
from functools import lru_cache


def _run(args, timeout=4):
    try:
        result = subprocess.run(
            args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=timeout, check=False,
        )
        return result.stdout.strip() if result.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _dpkg_version(package):
    if not shutil.which("dpkg-query"):
        return ""
    value = _run(["dpkg-query", "-W", "-f=${Version}", package])
    if value and not value.startswith("${") and "no packages found" not in value.lower():
        return value
    return ""


def _dist_version(*names):
    for name in names:
        try:
            return importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            continue
    return ""


def _binary_version(binary, args, pattern=None, dpkg=None):
    version = _dpkg_version(dpkg) if dpkg else ""
    if version:
        return version
    path = shutil.which(binary)
    if not path:
        return ""
    output = _run([path, *args])
    if not output:
        return ""
    if pattern:
        match = re.search(pattern, output, re.IGNORECASE | re.MULTILINE)
        return match.group(1).strip() if match else ""
    return output.splitlines()[0].strip()


@lru_cache(maxsize=1)
def get_package_versions():
    """Read versions from the actual running environment; never hardcode them."""
    return {
        "python": sys.version.split()[0],
        "aria2": _binary_version("aria2c", ["--version"], r"aria2 version ([^\s]+)", "aria2"),
        "qBittorrent": _binary_version("qbittorrent-nox", ["--version"], r"v?([0-9]+(?:\.[0-9A-Za-z+-]+)+)", "qbittorrent-nox")
            or _binary_version("zx_worker", ["--version"], r"v?([0-9]+(?:\.[0-9A-Za-z+-]+)+)"),
        "ZxZonegram": _dist_version("wzgram"),
        "rclone": _binary_version("rclone", ["version"], r"rclone v([^\s]+)", "rclone"),
        "yt-dlp": _dist_version("yt-dlp"),
        "ffmpeg": _binary_version("ffmpeg", ["-version"], r"ffmpeg version ([^\s]+)", "ffmpeg"),
        "7z": _binary_version("7z", ["--help"], r"7-Zip(?: \(a\))? ([^\s]+)", "7zip")
            or _binary_version("7zz", ["--help"], r"7-Zip(?: \(a\))? ([^\s]+)"),
        "Aiohttp": _dist_version("aiohttp"),
        "Google API": _dist_version("google-api-python-client"),
        "Megatools": _binary_version("megadl", ["--version"], r"([0-9]+(?:\.[0-9]+)+)"),
    }


# engine kind -> (label shown on the status card, key in get_package_versions)
_ENGINES = {
    "aria2": ("Aria2", "aria2"),
    "mega": ("Mega", "Megatools"),
    "ytdlp": ("Yt-dlp", "yt-dlp"),
    "qbit": ("qBit", "qBittorrent"),
    "ffmpeg": ("FFmpeg", "ffmpeg"),
    "7z": ("7z", "7z"),
}


def _clean_version(version: str) -> str:
    """'7:7.1.3-0+deb13u1' -> '7.1.3'. Calendar versions such as 2025.01.15 stay as they are."""
    match = re.match(r"(?:\d+:)?(\d+(?:\.\d+)+)", version or "")
    return match.group(1) if match else (version or "")


def engine_label(kind: str) -> str:
    """'Aria2 v1.37.0'. Without a detectable version, just the name."""
    name, key = _ENGINES[kind]
    version = _clean_version(get_package_versions().get(key, ""))
    return f"{name} v{version}" if version else name


def task_engine_label(task: dict) -> str:
    """Engine shown on a status card. The stage decides, so every task looks the same."""
    stage = str(task.get("stage", "")).lower()
    if "gdrive" in stage or task.get("destination") == "gdrive":
        return "rclone" if task.get("engine") == "rclone" else "GDrive API"
    if task.get("destination") == "clink":
        return "Cloud Host API"
    if "upload" in stage:
        return "Telegram"
    if "split" in stage:
        return engine_label("7z" if task.get("split_tool") == "7z" else "ffmpeg")
    if any(word in stage for word in ("extract", "zipping", "archiv", "compress")):
        return engine_label("7z")
    kind = task.get("engine_kind", "aria2")
    return engine_label(kind if kind in _ENGINES else "aria2")


def package_stats_text():
    versions = get_package_versions()
    names = list(versions)
    lines = ["◈ <b>Installed Packages</b>", "────────────────────────"]
    for index, name in enumerate(names):
        branch = "╰" if index == len(names) - 1 else "├"
        value = versions[name] or "No file"
        lines.append(f"{branch} <b>{name}:</b> <code>{value}</code>")
    return "\n".join(lines)


def task_limits_text(config):
    fields = (
        ("Max Concurrent Tasks", "MAX_CONCURRENT_TASKS"),
        ("Status Page Limit", "STATUS_PAGE_LIMIT"),
        ("User Max Tasks", "USER_MAX_TASKS"),
        ("Bot Tasks Limit", "BOT_TASKS_LIMIT"),
        ("Global Queue", "GLOBAL_QUEUE"),
        ("Download Queue", "DL_QUEUE"),
        ("Upload Queue", "UL_QUEUE"),
        ("Torrent Dead Timeout", "TORRENT_DEAD_TIMEOUT"),
    )
    lines = ["◈ <b>Tasks Limit Configuration</b>", "────────────────────────"]
    for index, (label, key) in enumerate(fields):
        branch = "╰" if index == len(fields) - 1 else "├"
        lines.append(f"{branch} <b>{label}:</b> <code>{getattr(config, key, 0)}</code>")
    return "\n".join(lines)
