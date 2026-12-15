"""Add the right extension to downloads that arrive without one."""
import os
import re

from bot.helper.files.file_naming import rename_path, sanitize_filename, split_ext

try:
    import magic
except ImportError:  # libmagic missing: the signature table below still works
    magic = None

_MIME_EXTS = {
    "application/zip": ".zip", "application/x-rar": ".rar", "application/vnd.rar": ".rar",
    "application/x-7z-compressed": ".7z", "application/gzip": ".gz", "application/x-xz": ".xz",
    "application/x-bzip2": ".bz2", "application/x-tar": ".tar", "application/zstd": ".zst",
    "application/x-iso9660-image": ".iso", "application/pdf": ".pdf",
    "application/epub+zip": ".epub", "application/vnd.android.package-archive": ".apk",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "video/mp4": ".mp4", "video/x-matroska": ".mkv", "video/webm": ".webm",
    "video/x-msvideo": ".avi", "video/quicktime": ".mov", "video/mp2t": ".ts",
    "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/x-m4a": ".m4a", "audio/flac": ".flac",
    "audio/ogg": ".ogg", "audio/x-wav": ".wav",
    "image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp",
}

_SIGNATURES = (
    (0, b"PK\x03\x04", ".zip"), (0, b"Rar!\x1a\x07", ".rar"), (0, b"7z\xbc\xaf\x27\x1c", ".7z"),
    (0, b"\x1f\x8b", ".gz"), (0, b"\xfd7zXZ\x00", ".xz"), (0, b"BZh", ".bz2"),
    (257, b"ustar", ".tar"), (0, b"%PDF", ".pdf"), (4, b"ftyp", ".mp4"),
    (0, b"\x1a\x45\xdf\xa3", ".mkv"), (0, b"\xff\xd8\xff", ".jpg"),
    (0, b"\x89PNG", ".png"), (0, b"GIF8", ".gif"), (0, b"ID3", ".mp3"),
)

# ".zip", ".part001" style. ".1080p" (starts with a digit) is not an extension.
_HAS_EXT = re.compile(r"\.([A-Za-z][A-Za-z0-9]{0,11}|7z|3gp|\d{3})$")


def detect_extension(path: str) -> str:
    if magic:
        try:
            ext = _MIME_EXTS.get(magic.from_file(path, mime=True))
            if ext:
                return ext
        except Exception:
            pass
    with open(path, "rb") as file:
        head = file.read(512)
    for offset, signature, ext in _SIGNATURES:
        if head[offset:offset + len(signature)] == signature:
            return ext
    return ""


def ensure_extension(path: str) -> str:
    """Return the path, renamed with a detected extension if it had none."""
    name = os.path.basename(path)
    if _HAS_EXT.search(split_ext(name)[1]):
        return path
    ext = detect_extension(path)
    return rename_path(path, sanitize_filename(name + ext)) if ext else path
