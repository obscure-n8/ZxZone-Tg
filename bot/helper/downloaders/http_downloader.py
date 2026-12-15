"""Streams one or many resolved HTTP files with combined progress."""
import asyncio
import os
import re
from urllib.parse import unquote, urlparse

from bot.helper.file_naming import sanitize_filename


class NotAFileError(RuntimeError):
    """The server answered with a web page instead of a file."""


def filename_from_disposition(value: str) -> str:
    """filename*= (RFC 5987) wins over filename=."""
    match = re.search(r"filename\*\s*=\s*([\w.-]*)'[^']*'([^;]+)", value or "", re.IGNORECASE)
    if match:
        encoded = match.group(2).strip().strip('"')
        try:
            return unquote(encoded, encoding=match.group(1) or "utf-8", errors="replace")
        except LookupError:
            return unquote(encoded)
    match = re.search(r'filename\s*=\s*"((?:\\.|[^"\\])*)"', value or "", re.IGNORECASE)
    if match:
        return unquote(re.sub(r"\\(.)", r"\1", match.group(1)))
    match = re.search(r"filename\s*=\s*([^;]+)", value or "", re.IGNORECASE)
    return unquote(match.group(1).strip()) if match else ""


async def _http_error(resp) -> str:
    """HTTP status plus the host's own explanation when it sends JSON."""
    detail = ""
    if "json" in resp.content_type:
        try:
            body = await resp.json(content_type=None)
            detail = str(body.get("message") or body.get("value") or "")
        except (ValueError, AttributeError):
            pass
    if "captcha" in detail:
        detail = "captcha required (rate limited). Try again later or use another link."
    return f"HTTP Error {resp.status}" + (f": {detail}" if detail else "")


def name_from_url(url: str, fallback: str) -> str:
    return sanitize_filename(unquote(urlparse(url).path.rstrip("/").split("/")[-1]), fallback)


def safe_join(root: str, rel_dir: str) -> str:
    parts = [sanitize_filename(p, "_") for p in rel_dir.replace("\\", "/").split("/")
             if p not in ("", ".", "..")]
    return os.path.join(root, *parts)


def unique_path(folder: str, name: str) -> str:
    base, ext = os.path.splitext(name)
    path, counter = os.path.join(folder, name), 1
    while os.path.exists(path):
        path = os.path.join(folder, f"{base} ({counter}){ext}")
        counter += 1
    return path


async def download_files(resolved, dest: str, session, reporter, check_size,
                         engine: str = "Direct", fallback: str = "zx_file") -> str:
    """Return the downloaded file's path, or the folder's path for folder links."""
    root = safe_join(dest, resolved.folder) if resolved.folder else dest
    os.makedirs(root, exist_ok=True)
    if resolved.folder:
        reporter.task["file_name"] = os.path.basename(root)
    total = sum(f.size for f in resolved.files)
    if any(not f.size for f in resolved.files):
        total = 0  # unknown until the server tells us (single file) or not at all
    check_size(total)

    done = checked = 0
    path = ""
    for item in resolved.files:
        headers = {"Accept-Encoding": "identity", **item.headers}
        async with session.get(item.url, headers=headers) as resp:
            if resp.status != 200:
                raise RuntimeError(await _http_error(resp))
            disposition = resp.headers.get("Content-Disposition", "")
            name = sanitize_filename(
                item.name or filename_from_disposition(disposition),
                name_from_url(str(resp.url), fallback),
            )
            if (resp.content_type == "text/html" and "attachment" not in disposition.lower()
                    and not name.lower().endswith((".html", ".htm"))):
                raise NotAFileError(
                    "This link opens a web page, not a file (private, expired or unsupported host)."
                )
            folder = safe_join(root, item.rel_dir)
            os.makedirs(folder, exist_ok=True)
            path = unique_path(folder, name)
            if not resolved.folder:
                reporter.task["file_name"] = name

            length = int(resp.headers.get("Content-Length", 0))
            if len(resolved.files) == 1 and length:
                total = length
                check_size(total)
            received = 0
            with open(path, "wb") as file:
                async for chunk in resp.content.iter_chunked(512 * 1024):
                    if reporter.cancelled:
                        raise asyncio.CancelledError
                    await asyncio.to_thread(file.write, chunk)
                    received += len(chunk)
                    done += len(chunk)
                    if done - checked >= 100 * 1024 * 1024:  # sizes may be unknown or wrong
                        check_size(done)
                        checked = done
                    await reporter.update("Downloading", done, total, engine=engine)
            if length and not resp.headers.get("Content-Encoding") and received != length:
                raise RuntimeError(f"Incomplete download: {name}")
    check_size(done)
    return root if resolved.folder else path
