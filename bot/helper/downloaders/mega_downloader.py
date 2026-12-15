"""Mega file and folder links through megatools' megadl.

Before megadl starts, the real name and size come from Mega's public API, so the
status card shows them (and an accurate percentage and ETA) from the first second.
Link keys never leave this process: names are decrypted locally.
"""
import asyncio
import base64
import json
import os
import random
import re
import shutil
from dataclasses import dataclass
from urllib.parse import urlparse

import aiohttp
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from bot import LOGGER
from bot.helper.files.file_naming import sanitize_filename

_API = "https://g.api.mega.co.nz/cs"
_TOTAL_RE = re.compile(rb"of ([\d.,]+)\s*(bytes|[KMGT]iB|[kMGT]B)")
_UNITS = {b"bytes": 1, b"KiB": 1024, b"MiB": 1024**2, b"GiB": 1024**3, b"TiB": 1024**4,
          b"kB": 1000, b"MB": 1000**2, b"GB": 1000**3, b"TB": 1000**4}
_FATAL = {  # API error codes that mean the download cannot work
    -9: "Mega link not found: it was deleted or the key is wrong.",
    -16: "Mega link is blocked (taken down for a terms violation).",
    -8: "Mega link has expired.",
}


@dataclass
class MegaInfo:
    name: str
    size: int
    files: int = 1


# ------------------------------------------------------------------ link + crypto
def _b64d(value: str) -> bytes:
    value = value.replace("-", "+").replace("_", "/").replace(",", "")
    return base64.b64decode(value + "=" * (-len(value) % 4))


def parse_mega_url(url: str):
    """Return (kind, node_id, key_bytes, sub_kind, sub_handle) or None."""
    parsed = urlparse(url)
    match = re.match(r"/(file|folder)/([\w-]+)", parsed.path)
    if match:  # new format: /file/ID#KEY  or  /folder/ID#KEY/file/HANDLE
        kind, node_id = match.groups()
        key, *rest = parsed.fragment.split("/")
        sub_kind, sub_handle = (rest + ["", ""])[:2]
    else:  # legacy format: #!ID!KEY  or  #F!ID!KEY[!HANDLE]
        parts = parsed.fragment.split("!")
        if len(parts) >= 3 and parts[0] == "":
            kind, node_id, key, sub_kind, sub_handle = "file", parts[1], parts[2], "", ""
        elif len(parts) >= 3 and parts[0] == "F":
            kind, node_id, key = "folder", parts[1], parts[2]
            sub_kind, sub_handle = ("file", parts[3]) if len(parts) > 3 else ("", "")
        else:
            return None
    try:
        key_bytes = _b64d(key)
    except ValueError:
        return None
    if len(key_bytes) not in (16, 32):
        return None
    return kind, node_id, key_bytes, sub_kind, sub_handle


def _aes(mode, key: bytes):
    return Cipher(algorithms.AES(key), mode)


def _fold(key: bytes) -> bytes:
    """A file key holds the AES key XOR-ed with the nonce/MAC half."""
    return bytes(a ^ b for a, b in zip(key[:16], key[16:])) if len(key) == 32 else key


def _decrypt_attrs(attrs_b64: str, key: bytes) -> dict:
    decryptor = _aes(modes.CBC(b"\0" * 16), _fold(key)).decryptor()
    raw = decryptor.update(_b64d(attrs_b64)) + decryptor.finalize()
    if not raw.startswith(b"MEGA"):
        raise ValueError("wrong key")
    return json.loads(raw[4:].split(b"\0", 1)[0].decode("utf-8", errors="replace"))


def _decrypt_node_key(node_key: str, master: bytes) -> bytes:
    """Node keys look like 'handle:ENCRYPTED' (several can be joined by '/')."""
    for part in node_key.split("/"):
        if ":" not in part:
            continue
        encrypted = _b64d(part.split(":", 1)[1])
        if len(encrypted) % 16:
            continue
        decryptor = _aes(modes.ECB(), master).decryptor()
        return decryptor.update(encrypted) + decryptor.finalize()
    raise ValueError("no usable key")


# ------------------------------------------------------------------ API
class MegaLinkError(RuntimeError):
    """The link can never work; stop before downloading."""


async def _api(session, payload: dict, node: str = ""):
    params = {"id": str(random.randint(0, 2**31 - 1))}
    if node:
        params["n"] = node
    async with session.post(_API, params=params, json=[payload]) as resp:
        data = await resp.json(content_type=None)
    code = data if isinstance(data, int) else (data[0] if data and isinstance(data[0], int) else 0)
    if code < 0:
        if code in _FATAL:
            raise MegaLinkError(_FATAL[code])
        raise RuntimeError(f"Mega API error {code}")
    return data[0]


async def _folder_info(session, node_id, master, sub_kind, sub_handle) -> MegaInfo:
    listing = (await _api(session, {"a": "f", "c": 1, "r": 1}, node=node_id))["f"]
    nodes = {}
    for node in listing:
        try:
            key = _decrypt_node_key(node["k"], master)
            name = _decrypt_attrs(node["a"], key)["n"]
        except (KeyError, ValueError):
            continue  # a node we cannot decrypt is skipped
        nodes[node["h"]] = {"p": node.get("p", ""), "t": node["t"], "name": name, "s": int(node.get("s", 0))}

    def inside(handle, top):  # is handle top, or below it?
        while handle in nodes:
            if handle == top:
                return True
            handle = nodes[handle]["p"]
        return False

    root = sub_handle if sub_handle in nodes else node_id
    if root not in nodes:  # the folder's own node has no parent in the listing
        root = next((h for h, n in nodes.items() if n["p"] not in nodes), "")
    files = [n for h, n in nodes.items() if n["t"] == 0 and inside(h, root)]
    if not files:
        raise MegaLinkError("This Mega folder has no downloadable files.")
    name = nodes[root]["name"] if root in nodes else node_id
    return MegaInfo(name, sum(n["s"] for n in files), len(files))


async def fetch_mega_info(url: str):
    """Name, total size and file count, or None if Mega's API cannot be read."""
    parsed = parse_mega_url(url)
    if not parsed:
        return None
    kind, node_id, key, sub_kind, sub_handle = parsed
    try:
        timeout = aiohttp.ClientTimeout(total=20)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            if kind == "file":
                info = await _api(session, {"a": "g", "p": node_id})
                return MegaInfo(_decrypt_attrs(info["at"], key)["n"], int(info["s"]))
            return await _folder_info(session, node_id, key, sub_kind, sub_handle)
    except MegaLinkError:
        raise
    except Exception as e:  # network, format or key problems: fall back to megadl's output
        LOGGER.warning(f"Could not read Mega metadata: {e}")
        return None


# ------------------------------------------------------------------ download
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
    reporter.task["engine_kind"] = "mega"
    await reporter.update("Resolving link")

    info = await fetch_mega_info(url)
    total = info.size if info else 0
    if info:
        reporter.task["file_name"] = sanitize_filename(info.name, reporter.task["file_name"])
        check_size(total)  # refuse over-limit links before downloading anything

    folder = os.path.join(dest, "mega")
    os.makedirs(folder, exist_ok=True)
    is_folder = "/folder/" in url or "#F!" in url
    proc = await asyncio.create_subprocess_exec(
        binary, "--ignore-config-file", "--no-ask-password", "--path", folder, url,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    tail = b""

    async def read_output():
        nonlocal total, tail
        while chunk := await proc.stdout.read(1024):
            tail = (tail + chunk)[-300:]
            match = _TOTAL_RE.search(tail)
            if match and not total and not is_folder:  # only if the API gave no size
                total = int(float(match.group(1).replace(b",", b".")) * _UNITS[match.group(2)])

    readers = [asyncio.create_task(read_output()), asyncio.create_task(proc.stderr.read())]
    try:
        await reporter.update("Downloading", 0, total)
        while proc.returncode is None:
            if reporter.cancelled:
                raise asyncio.CancelledError
            size = await asyncio.to_thread(_folder_size, folder)
            check_size(max(size, total))
            await reporter.update("Downloading", min(size, total) if total else size, total)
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
    done = _folder_size(folder)
    check_size(done)
    await reporter.update("Downloading", done, done)  # show 100% before the next stage
    path = os.path.join(folder, entries[0]) if len(entries) == 1 else folder
    reporter.task["file_name"] = sanitize_filename(os.path.basename(path))
    return path
