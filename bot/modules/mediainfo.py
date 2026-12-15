"""Generate MediaInfo reports for Telegram media and public HTTP media URLs."""
import asyncio
import html
import ipaddress
import json
import os
import re
import socket
import tempfile
from urllib.parse import unquote, urljoin, urlsplit

import aiohttp
from wzgram import filters
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton

from bot import LOGGER
from bot.core.config_manager import ZxConfig
from bot.core.zx_client import ZxClient
from bot.helper.common.utils import format_size
from bot.helper.security.security import is_authorized

_MAX_SAMPLE_SIZE = 8 * 1024 * 1024
_TELEGRAPH_TOKEN = None
_TELEGRAPH_LOCK = asyncio.Lock()


class _PublicResolver(aiohttp.abc.AbstractResolver):
    async def resolve(self, host, port=0, family=socket.AF_INET):
        loop = asyncio.get_running_loop()
        infos = await loop.getaddrinfo(host, port, family=family, type=socket.SOCK_STREAM)
        records = []
        for resolved_family, socktype, proto, _canonname, sockaddr in infos:
            address = sockaddr[0]
            if not ipaddress.ip_address(address).is_global:
                raise OSError("MediaInfo URLs must resolve to public IP addresses.")
            records.append({
                "hostname": host,
                "host": address,
                "port": port,
                "family": resolved_family,
                "proto": proto,
                "flags": 0,
            })
        if not records:
            raise OSError("The media URL host did not resolve.")
        return records

    async def close(self):
        return None


def _validate_url(url):
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Provide a direct HTTP or HTTPS media URL.")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing embedded credentials are not supported.")
    if parsed.hostname.lower() in ("localhost",):
        raise ValueError("MediaInfo URLs must point to a public host.")
    try:
        address = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        address = None
    if address is not None and not address.is_global:
        raise ValueError("MediaInfo URLs must point to a public host.")
    return parsed


async def _download_url_sample(url, path):
    connector = aiohttp.TCPConnector(resolver=_PublicResolver())
    timeout = aiohttp.ClientTimeout(total=60, connect=15, sock_read=30)
    async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
        current = url
        response = None
        for _ in range(6):
            _validate_url(current)
            response = await session.get(
                current,
                headers={"Range": f"bytes=0-{_MAX_SAMPLE_SIZE - 1}"},
                allow_redirects=False,
            )
            if response.status in (301, 302, 303, 307, 308):
                location = response.headers.get("Location")
                response.release()
                if not location:
                    raise RuntimeError("The media URL returned an invalid redirect.")
                current = urljoin(current, location)
                continue
            break
        else:
            raise RuntimeError("The media URL redirected too many times.")

        async with response:
            if response.status < 200 or response.status >= 300:
                raise RuntimeError(f"The media URL returned HTTP {response.status}.")
            content_range = response.headers.get("Content-Range", "")
            match = re.search(r"/(\d+)$", content_range)
            size = int(match.group(1)) if match else int(response.headers.get("Content-Length", 0) or 0)
            written = 0
            with open(path, "wb") as target:
                async for chunk in response.content.iter_chunked(256 * 1024):
                    remaining = _MAX_SAMPLE_SIZE - written
                    if remaining <= 0:
                        break
                    chunk = chunk[:remaining]
                    target.write(chunk)
                    written += len(chunk)
                    if written >= _MAX_SAMPLE_SIZE:
                        break
            if not written:
                raise RuntimeError("The media URL returned an empty response.")
            return size, written


async def _download_telegram_sample(media, path):
    size = int(getattr(media, "file_size", 0) or 0)
    written = 0
    with open(path, "wb") as target:
        async for chunk in ZxClient.bot.stream_media(media, limit=8):
            remaining = _MAX_SAMPLE_SIZE - written
            if remaining <= 0:
                break
            chunk = chunk[:remaining]
            target.write(chunk)
            written += len(chunk)
            if written >= _MAX_SAMPLE_SIZE:
                break
    if not written:
        raise RuntimeError("Could not read a sample from the replied Telegram media.")
    return size or written, written


async def _run_mediainfo(path):
    try:
        process = await asyncio.create_subprocess_exec(
            "mediainfo", "--Output=JSON", path,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("The mediainfo command-line tool is not installed.") from exc
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=45)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        raise RuntimeError("MediaInfo analysis timed out.")
    if process.returncode:
        details = stderr.decode(errors="replace").strip()
        raise RuntimeError(details[-400:] or "MediaInfo could not analyze this sample.")
    try:
        return json.loads(stdout.decode(errors="replace"))
    except ValueError as exc:
        raise RuntimeError("MediaInfo returned invalid JSON output.") from exc


async def _telegraph_post(session, endpoint, payload):
    async with session.post(f"https://api.telegra.ph/{endpoint}", json=payload) as response:
        result = await response.json(content_type=None)
    if not result.get("ok"):
        raise RuntimeError(str(result.get("error") or "Telegraph API request failed."))
    return result["result"]


async def _publish_report(title, tracks, file_name, file_size):
    global _TELEGRAPH_TOKEN
    timeout = aiohttp.ClientTimeout(total=30)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with _TELEGRAPH_LOCK:
            if not _TELEGRAPH_TOKEN:
                account = await _telegraph_post(session, "createAccount", {
                    "short_name": "ZxZone",
                    "author_name": "ZxZone MediaInfo",
                })
                _TELEGRAPH_TOKEN = account["access_token"]

        content = [
            {"tag": "h3", "children": ["General"]},
            {"tag": "pre", "children": [
                f"File name: {file_name}\nFile size: {format_size(file_size) if file_size else 'Unknown'}"
            ]},
        ]
        sections = (
            ("Video", "Video"),
            ("Audio", "Audio"),
            ("Text", "Text / Subtitles"),
        )
        found = False
        for track_type, label in sections:
            section = []
            for track in tracks:
                if track.get("@type") != track_type:
                    continue
                lines = []
                for key in (
                    "Format", "Format_Profile", "CodecID", "Width", "Height",
                    "FrameRate", "BitRate", "Channel(s)", "SamplingRate",
                    "Language", "Title", "Duration",
                ):
                    value = track.get(key)
                    if value not in (None, ""):
                        lines.append(f"{key}: {value}")
                if lines:
                    section.append("\n".join(lines))
            if section:
                found = True
                content.extend([
                    {"tag": "h3", "children": [label]},
                    {"tag": "pre", "children": ["\n\n".join(section)[:12000]]},
                ])
        for track in tracks:
            if track.get("@type") == "General":
                general_lines = []
                for key in ("Format", "Format_Profile", "Duration", "OverallBitRate", "Encoded_Date"):
                    value = track.get(key)
                    if value not in (None, ""):
                        general_lines.append(f"{key}: {value}")
                if general_lines:
                    content[1]["children"][0] += "\n" + "\n".join(general_lines)
                break
        if not found:
            content.extend([
                {"tag": "h3", "children": ["Media tracks"]},
                {"tag": "p", "children": ["No video, audio, or subtitle tracks were detected in the sample."]},
            ])

        page = await _telegraph_post(session, "createPage", {
            "access_token": _TELEGRAPH_TOKEN,
            "title": title[:128],
            "content": json.dumps(content, ensure_ascii=False),
            "author_name": "ZxZone MediaInfo",
        })
    return f"https://telegra.ph/{page['path']}"


def _media_from_message(message):
    for kind in ("video", "document", "audio"):
        media = getattr(message, kind, None)
        if media:
            return media
    return None


def _safe_filename(name, fallback):
    name = re.sub(r'[\\/:*?"<>|]', "_", os.path.basename(name or "")).strip().strip(".")
    return (name[:180] or fallback)


def _media_name(media, fallback):
    name = getattr(media, "file_name", None)
    if not name:
        mime = getattr(media, "mime_type", "") or ""
        extension = ".mp4" if mime.startswith("video/") else ".media"
        name = f"telegram_media{extension}"
    return _safe_filename(name, fallback)


def load_mediainfo_handlers():
    bot = ZxClient.bot
    suffix = ZxConfig.CMD_SUFFIX

    @bot.on_message(filters.command([f"mediainfo{suffix}", "mi"]))
    async def mediainfo_cmd(_, message):
        if not is_authorized(message):
            return await message.reply_text("◈ <b>Unauthorized User / Chat</b>")
        progress = await message.reply_text("◈ <b>Generating MediaInfo report...</b>")
        try:
            command_parts = (message.text or message.caption or "").split(maxsplit=1)
            url = command_parts[1].strip() if len(command_parts) > 1 else ""
            media_message = message.reply_to_message if not url else None
            if not url and media_message:
                replied_text = media_message.text or media_message.caption or ""
                match = re.search(r"https?://\S+", replied_text)
                if match:
                    url = match.group(0).rstrip(")]>.,")
            media = _media_from_message(media_message) if media_message else None
            if not url and not media:
                raise ValueError("Reply to a video, document, or audio file, or provide a direct HTTP/HTTPS media URL.")

            with tempfile.TemporaryDirectory(prefix="zx-mediainfo-") as workdir:
                if url:
                    parsed = _validate_url(url)
                    file_name = _safe_filename(os.path.basename(unquote(parsed.path)), "media")
                    sample_path = os.path.join(workdir, file_name)
                    size, sampled = await _download_url_sample(url, sample_path)
                else:
                    file_name = _media_name(media, "telegram_media")
                    sample_path = os.path.join(workdir, file_name)
                    size, sampled = await _download_telegram_sample(media, sample_path)
                result = await _run_mediainfo(sample_path)
                tracks = (result.get("media") or {}).get("track") or []
                page_url = await _publish_report(
                    f"MediaInfo — {file_name}", tracks, file_name, size
                )

            note = (
                f"\n<i>Analyzed sample: {format_size(sampled)}.</i>"
                if not size or sampled < size else ""
            )
            size_text = format_size(size) if size else "Unknown"
            await progress.edit_text(
                "◈ <b>MediaInfo Ready</b>\n────────────────────────\n"
                f"├ File : <code>{html.escape(file_name)}</code>\n"
                f"├ Size : <code>{size_text}</code>{note}",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton("View MediaInfo", url=page_url),
                    InlineKeyboardButton("Close", callback_data=f"mi_close_{message.from_user.id if message.from_user else 0}"),
                ]]),
                disable_web_page_preview=True,
            )
        except Exception as exc:
            LOGGER.warning("MediaInfo request failed: %s", exc)
            await progress.edit_text(
                f"◈ <b>MediaInfo failed</b>\n────────────────────────\n{html.escape(str(exc)[:500])}"
            )

    @bot.on_callback_query(filters.regex(r"^mi_close_\d+$"))
    async def mediainfo_close(_, query):
        uid = int(query.data.rsplit("_", 1)[1])
        if query.from_user.id != uid:
            return await query.answer("Only the requester can close this card.", show_alert=True)
        await query.message.delete()
        await query.answer()
