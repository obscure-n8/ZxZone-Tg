"""Mega file and folder links through megatools' megadl."""
import asyncio
import os
import re
import shutil

from bot.helper.file_naming import sanitize_filename

_TOTAL_RE = re.compile(rb"of ([\d.,]+)\s*(bytes|[KMGT]iB|[kMGT]B)")
_UNITS = {b"bytes": 1, b"KiB": 1024, b"MiB": 1024**2, b"GiB": 1024**3, b"TiB": 1024**4,
          b"kB": 1000, b"MB": 1000**2, b"GB": 1000**3, b"TB": 1000**4}


def _folder_size(folder: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(folder):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:  # temp file renamed meanwhile
                pass
    return total


async def download_mega(url: str, dest: str, reporter, check_size) -> str:
    binary = shutil.which("megadl")
    if not binary:
        raise RuntimeError("megadl is not installed on this server (package: megatools).")
    folder = os.path.join(dest, "mega")
    os.makedirs(folder, exist_ok=True)
    is_folder = "/folder/" in url or "#F!" in url
    proc = await asyncio.create_subprocess_exec(
        binary, "--ignore-config-file", "--no-ask-password", "--path", folder, url,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    total, tail = 0, b""

    async def read_output():
        nonlocal total, tail
        while chunk := await proc.stdout.read(1024):
            tail = (tail + chunk)[-300:]
            match = _TOTAL_RE.search(tail)
            if match and not is_folder:  # a folder prints per-file totals only
                total = int(float(match.group(1).replace(b",", b".")) * _UNITS[match.group(2)])

    readers = [asyncio.create_task(read_output()), asyncio.create_task(proc.stderr.read())]
    try:
        await reporter.update("Downloading", 0, 0, engine="Mega")
        while proc.returncode is None:
            if reporter.cancelled:
                raise asyncio.CancelledError
            size = await asyncio.to_thread(_folder_size, folder)
            check_size(max(size, total))
            await reporter.update("Downloading", min(size, total or size), total, engine="Mega")
            try:
                await asyncio.wait_for(proc.wait(), 2)
            except asyncio.TimeoutError:
                pass
        await readers[0]
        errors = (await readers[1]).decode(errors="replace").strip()
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
        for reader in readers:
            reader.cancel()

    entries = os.listdir(folder)
    if proc.returncode != 0 or not entries:
        raise RuntimeError(f"Mega download failed: {errors[-300:] or 'no files received'}")
    check_size(_folder_size(folder))
    path = os.path.join(folder, entries[0]) if len(entries) == 1 else folder
    reporter.task["file_name"] = sanitize_filename(os.path.basename(path))
    return path
