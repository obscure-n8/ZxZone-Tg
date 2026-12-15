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
        "Mega CMD": _binary_version("mega-version", [], r"([0-9]+(?:\.[0-9A-Za-z+-]+)+)")
            or _binary_version("mega-cmd", ["--version"], r"([0-9]+(?:\.[0-9A-Za-z+-]+)+)"),
    }


def version_label(name):
    aliases = {
        "Telegram": ("ZxZonegram", "Telegram"),
        "Direct": ("Aiohttp", "Direct"),
        "HTTP": ("Aiohttp", "HTTP"),
    }
    key, display = aliases.get(name, (name, name))
    version = get_package_versions().get(key, "")
    if not version:
        return display
    if name in ("Telegram", "Direct", "HTTP"):
        return f"{display} ({key} v{version})"
    return f"{display} v{version}"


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
