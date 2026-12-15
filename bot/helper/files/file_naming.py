"""Safe file names, extension preservation and user prefix/suffix."""
import os
import re

from bot.core.config_manager import ZxConfig

_COMPOUND_EXTS = (".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst")

_KNOWN_EXTS = {
    ".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v", ".ts", ".3gp",
    ".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".aac",
    ".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp",
    ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".zst", ".tgz", ".iso",
    ".pdf", ".epub", ".txt", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".csv",
    ".srt", ".ass", ".vtt", ".json", ".apk", ".exe", ".msi", ".dmg", ".bin", ".img",
}

# Bytes. Leaves room for ".media-part001.mkv" under the 255-byte filesystem limit.
_MAX_NAME_BYTES = 200


def split_ext(name: str) -> tuple[str, str]:
    lower = name.lower()
    for ext in _COMPOUND_EXTS:
        if lower.endswith(ext) and len(name) > len(ext):
            return name[:-len(ext)], name[-len(ext):]
    return os.path.splitext(name)


def _cut_bytes(value: str, limit: int) -> str:
    return value.encode()[:max(limit, 0)].decode(errors="ignore")


def sanitize_filename(name: str, fallback: str = "file") -> str:
    name = re.sub(r'[\\/*?:"<>|\x00-\x1f]', "_", name or "").strip().lstrip(".")
    if not name:
        return fallback
    if len(name.encode()) > _MAX_NAME_BYTES:
        base, ext = split_ext(name)
        ext = _cut_bytes(ext, 20)
        name = _cut_bytes(base, _MAX_NAME_BYTES - len(ext.encode())) + ext
    return name


def rename_with_ext(new_name: str, original_name: str) -> str:
    """Use new_name, keeping the original extension unless the user typed one.

    "Show.S01.1080p" is not treated as having the extension ".1080p".
    """
    new_name = sanitize_filename(new_name, original_name)
    original_ext = split_ext(original_name)[1]
    typed_ext = split_ext(new_name)[1].lower()
    if typed_ext and (typed_ext in _KNOWN_EXTS or typed_ext in _COMPOUND_EXTS
                      or typed_ext == original_ext.lower()):
        return new_name
    return sanitize_filename(new_name + original_ext, original_name)


def apply_user_affixes(name: str, user_data: dict) -> str:
    base, ext = split_ext(name)
    prefix = user_data.get("file_prefix")
    suffix = user_data.get("file_suffix")
    prefix = ZxConfig.FILE_PREFIX if prefix is None else prefix
    suffix = ZxConfig.FILE_SUFFIX if suffix is None else suffix
    prefix = f"{prefix} " if prefix else ""
    suffix = f" {suffix}" if suffix else ""
    return sanitize_filename(f"{prefix}{base}{suffix}{ext}", name)


def rename_path(path: str, new_name: str) -> str:
    """Rename a file inside its own folder without overwriting another file."""
    folder = os.path.dirname(path)
    destination = os.path.join(folder, new_name)
    if destination == path:
        return path
    base, ext = split_ext(new_name)
    counter = 1
    while os.path.exists(destination):
        destination = os.path.join(folder, f"{base} ({counter}){ext}")
        counter += 1
    os.rename(path, destination)
    return destination
