"""Yt-dlp and qBittorrent leech handlers for ZxZone.

Only downloads streams/torrents the user is authorized to access. DRM-protected
streams are intentionally not decrypted or bypassed.
"""
import asyncio
import os
import re
import shutil
import time
import uuid
from pathlib import Path

import qbittorrentapi
import yt_dlp
from wzgram import filters
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton

from bot import LOGGER
from bot.core.config_manager import ZxConfig
from bot.core.db_manager import DbManager
from bot.core.zx_client import ZxClient
from bot.helper.media_utils import is_video, get_media_info, take_thumbnail, split_file
from bot.helper.utils import format_size, format_time, get_progress_bar
from bot.helper.security import is_authorized, check_storage_and_limit
from bot.modules.user_settings import THUMB_DIR

TASKS = {}
PENDING_YTDL = {}
QBT_PROCESS = None
QBT_CLIENT = None
QBT_LOCK = asyncio.Lock()


def _buttons(gid):
    return InlineKeyboardMarkup([[InlineKeyboardButton("Refresh", callback_data=f"adv_refresh_{gid}"),
                                  InlineKeyboardButton("Cancel", callback_data=f"adv_cancel_{gid}")]])


def _clean_name(value, fallback):
    value = re.sub(r'[\\/*?:"<>|]', '_', value or '').strip().strip('.')
    return (value[:180] or fallback)


def _target_chat(message, user_data):
    dest = user_data.get("leech_dest", "Current Chat")
    if str(dest).lstrip('-').isdigit():
        return int(dest)
    if str(ZxConfig.EL_CHANNEL).lstrip('-').isdigit():
        return int(ZxConfig.EL_CHANNEL)
    return message.chat.id


async def _status(task, text):
    task["text"] = text
    try:
        await task["message"].edit_text(text, reply_markup=_buttons(task["gid"]))
    except Exception:
        pass


async def _auto_refresh(task):
    while not task.get("done"):
        await asyncio.sleep(10)
        if task.get("done"):
            break
        try:
            await task["message"].edit_text(task.get("text", "Working..."), reply_markup=_buttons(task["gid"]))
        except Exception:
            pass


async def _ensure_qbt():
    """Start local qBittorrent-nox with a localhost-only WebUI."""
    global QBT_PROCESS, QBT_CLIENT

    async with QBT_LOCK:
        if QBT_CLIENT:
            try:
                await asyncio.to_thread(QBT_CLIENT.app_version)
                return QBT_CLIENT
            except Exception:
                QBT_CLIENT = None

        # Stop a stale process before starting a fresh instance.
        if QBT_PROCESS and QBT_PROCESS.returncode is None:
            QBT_PROCESS.terminate()
            try:
                await asyncio.wait_for(QBT_PROCESS.wait(), timeout=5)
            except asyncio.TimeoutError:
                QBT_PROCESS.kill()
                await QBT_PROCESS.wait()

        # qBittorrent-nox reads its default Linux configuration from this path.
        config_dir = Path.home() / ".config" / "qBittorrent"
        config_dir.mkdir(parents=True, exist_ok=True)
        config_file = config_dir / "qBittorrent.conf"
        config_file.write_text(
            "[LegalNotice]\n"
            "Accepted=true\n"
            "[Preferences]\n"
            "WebUI\\Address=127.0.0.1\n"
            "WebUI\\Port=8090\n"
            "WebUI\\LocalHostAuth=false\n"
            "WebUI\\CSRFProtection=false\n",
            encoding="utf-8",
        )

        # Newer qBittorrent-nox builds do not accept --webui-port as a CLI flag.
        # The port and authentication settings are read from qBittorrent.conf.
        QBT_PROCESS = await asyncio.create_subprocess_exec(
            "qbittorrent-nox",
            "--confirm-legal-notice",
        )

        # LocalHostAuth=false permits unauthenticated requests from 127.0.0.1.
        # Do not wait for or parse a temporary stdout password.
        QBT_CLIENT = qbittorrentapi.Client(
            host="127.0.0.1",
            port=8090,
            username="",
            password="",
            REQUESTS_ARGS={"timeout": 5},
        )

        deadline = time.monotonic() + 30
        last_error = None
        while time.monotonic() < deadline:
            if QBT_PROCESS.returncode is not None:
                QBT_CLIENT = None
                raise RuntimeError(
                    "qBittorrent-nox exited during startup "
                    f"(exit code: {QBT_PROCESS.returncode})."
                )
            try:
                await asyncio.to_thread(QBT_CLIENT.app_version)
                return QBT_CLIENT
            except Exception as exc:
                last_error = exc
                await asyncio.sleep(1)

        QBT_CLIENT = None
        raise RuntimeError(
            "qBittorrent WebUI did not become available at "
            f"http://127.0.0.1:8090 within 30 seconds: {last_error}"
        )


async def _upload_result(task, file_path, start_time, mode):
    gid = task["gid"]
    message = task["source_message"]
    uid = message.from_user.id if message.from_user else 0
    user_data = DbManager.get_user_data(uid)
    uploader = ZxClient.user if (ZxConfig.USER_TRANSMISSION and ZxClient.user) else ZxClient.bot
    target = _target_chat(message, user_data)
    split_cap = ZxClient.MAX_SPLIT_SIZE if ZxClient.IS_PREMIUM_USER else 2_000_000_000
    split_size = min(int(user_data.get("split_size", ZxConfig.DEFAULT_SPLIT_SIZE)), split_cap)
    parts = await split_file(file_path, split_size, user_data.get("equal_splits", ZxConfig.EQUAL_PARTS))
    thumb_file = os.path.join(THUMB_DIR, f"{uid}.jpg")
    custom_thumb = thumb_file if os.path.exists(thumb_file) else None
    for idx, part in enumerate(parts, 1):
        if task.get("cancelled"):
            raise asyncio.CancelledError
        size = os.path.getsize(part)
        caption = (f"◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗧𝗮𝘀𝗸 𝗖𝗼𝗺𝗽𝗹𝗲𝘁𝗲𝗱</b>\n"
                   "────────────────────────\n"
                   f"┌ Name : <code>{os.path.basename(part)}</code>\n"
                   f"├ Size : {format_size(size)}\n├ Mode : {mode}\n"
                   f"├ Part : {idx}/{len(parts)}\n├ Time : {format_time(time.time()-start_time)}\n"
                   f"└ User : {message.from_user.mention if message.from_user else 'User'}")
        async def progress(current, total):
            if task.get("cancelled"):
                raise asyncio.CancelledError
            now = time.monotonic()
            if now - task.get("last_progress_edit", 0) >= 5:
                task["last_progress_edit"] = now
                elapsed = max(0.1, time.time() - start_time)
                pct = current * 100 / total if total else 0
                await _status(task, f"◈ <b>{ZxConfig.BOT_HEADER_TEXT}</b>\n────────────────────────\n"
                             f"┌ <code>{os.path.basename(part)}</code>\n├ [{get_progress_bar(pct)}] {pct:.1f}%\n"
                             f"├ Stage : Uploading ({idx}/{len(parts)})\n├ Size : {format_size(current)} / {format_size(total)}\n"
                             f"├ Speed : {format_size(current/elapsed)}/s\n└ GID : <code>{gid}</code>")
        if len(parts) == 1 and is_video(part):
            duration, width, height = await get_media_info(part)
            thumb = custom_thumb or await take_thumbnail(part, os.path.dirname(part), duration)
            await uploader.send_video(chat_id=target, video=part, caption=caption, duration=duration,
                                       width=width, height=height, thumb=thumb,
                                       supports_streaming=True, progress=progress)
        elif len(parts) == 1 and part.lower().endswith((".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".aac")):
            await uploader.send_audio(chat_id=target, audio=part, caption=caption, progress=progress)
        else:
            await uploader.send_document(chat_id=target, document=part, caption=caption,
                                          thumb=custom_thumb, progress=progress)


async def _run_ytdlp(task, url, quality, custom_name=None):
    gid = task["gid"]
    folder = task["folder"]
    os.makedirs(folder, exist_ok=True)
    started = time.time()
    await _status(task, f"◈ <b>{ZxConfig.BOT_HEADER_TEXT}</b>\n────────────────────────\n┌ Stage : Downloading\n├ Quality : {quality}\n└ GID : <code>{gid}</code>")
    loop = asyncio.get_running_loop()
    last_edit = [0.0]
    def hook(data):
        if task.get("cancelled"):
            raise yt_dlp.utils.DownloadError("Task cancelled by user")
        now = time.monotonic()
        if now - last_edit[0] < 4:
            return
        last_edit[0] = now
        downloaded = data.get("downloaded_bytes", 0)
        total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
        speed = data.get("速度") or data.get("speed") or 0
        pct = downloaded * 100 / total if total else 0
        txt = (f"◈ <b>{ZxConfig.BOT_HEADER_TEXT}</b>\n────────────────────────\n"
               f"┌ Stage : Downloading (yt-dlp)\n├ [{get_progress_bar(pct)}] {pct:.1f}%\n"
               f"├ Size : {format_size(downloaded)} / {format_size(total)}\n"
               f"├ Speed : {format_size(speed)}/s\n└ GID : <code>{gid}</code>")
        asyncio.run_coroutine_threadsafe(_status(task, txt), loop)
    def download():
        opts = {"format": quality, "outtmpl": os.path.join(folder, "%(title).150B.%(ext)s"),
                "merge_output_format": "mkv", "noplaylist": True, "progress_hooks": [hook],
                "quiet": True, "no_warnings": True, "continuedl": True}
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            return ydl.prepare_filename(info)
    path = await asyncio.to_thread(download)
    if task.get("cancelled"):
        raise asyncio.CancelledError
    if not os.path.exists(path):
        candidates = [str(p) for p in Path(folder).glob("*") if p.is_file()]
        if not candidates:
            raise RuntimeError("yt-dlp finished but no output file was found")
        path = max(candidates, key=os.path.getsize)
    if custom_name:
        new_path = os.path.join(folder, _clean_name(custom_name, os.path.basename(path)))
        if not os.path.splitext(new_path)[1]:
            new_path += os.path.splitext(path)[1]
        os.replace(path, new_path)
        path = new_path
    ok, reason = check_storage_and_limit(os.path.getsize(path), ZxConfig.YTDLP_LIMIT)
    if not ok:
        raise RuntimeError(reason)
    await _status(task, f"◈ <b>{ZxConfig.BOT_HEADER_TEXT}</b>\n────────────────────────\n┌ Stage : Preparing Upload\n├ File : <code>{os.path.basename(path)}</code>\n└ GID : <code>{gid}</code>")
    await _upload_result(task, path, started, "Leech (yt-dlp)")


async def _run_qbt(task, magnet_or_url, custom_name=None):
    gid = task["gid"]
    folder = task["folder"]
    os.makedirs(folder, exist_ok=True)
    started = time.time()
    client = await _ensure_qbt()
    if task.get("cancelled"):
        raise asyncio.CancelledError
    before = {t.hash for t in await asyncio.to_thread(client.torrents_info)}
    await asyncio.to_thread(client.torrents_add, urls=magnet_or_url, save_path=os.path.abspath(folder), is_paused=False)
    torrent = None
    for _ in range(40):
        if task.get("cancelled"):
            raise asyncio.CancelledError
        torrents = await asyncio.to_thread(client.torrents_info)
        added = [t for t in torrents if t.hash not in before]
        if added:
            torrent = added[0]
            break
        await asyncio.sleep(0.5)
    if not torrent:
        raise RuntimeError("qBittorrent did not register the torrent")
    task["torrent_hash"] = torrent.hash
    while True:
        if task.get("cancelled"):
            await asyncio.to_thread(client.torrents_delete, torrent_hashes=torrent.hash, delete_files=True)
            raise asyncio.CancelledError
        info = await asyncio.to_thread(client.torrents_info, torrent_hashes=torrent.hash)
        if not info:
            raise RuntimeError("Torrent disappeared from qBittorrent")
        t = info[0]
        pct = float(t.progress) * 100
        status = str(t.state)
        await _status(task, f"◈ <b>{ZxConfig.BOT_HEADER_TEXT}</b>\n────────────────────────\n"
                     f"┌ <code>{t.name}</code>\n├ [{get_progress_bar(pct)}] {pct:.2f}%\n"
                     f"├ Stage : Torrent Downloading\n├ Size : {format_size(t.downloaded)} / {format_size(t.size)}\n"
                     f"├ Speed : {format_size(t.dlspeed)}/s | ETA : {format_time(t.eta if t.eta >= 0 else 0)}\n"
                     f"├ State : {status}\n└ GID : <code>{gid}</code>")
        if pct >= 99.99 and t.amount_left == 0:
            break
        if status in ("error", "missingFiles"):
            raise RuntimeError(f"qBittorrent state: {status}")
        await asyncio.sleep(5)
    if custom_name:
        # Rename a single-file torrent only; multi-file folder names are left intact.
        content = t.content_path
        if os.path.isfile(content):
            dest = os.path.join(folder, _clean_name(custom_name, os.path.basename(content)))
            os.replace(content, dest)
            content = dest
    else:
        content = t.content_path
    files = []
    if os.path.isfile(content):
        files = [content]
    elif os.path.isdir(content):
        files = [str(p) for p in Path(content).rglob("*") if p.is_file()]
    if not files:
        raise RuntimeError("Torrent completed but no downloaded files were found")
    await asyncio.to_thread(client.torrents_delete, torrent_hashes=torrent.hash, delete_files=False)
    for path in files:
        if task.get("cancelled"):
            raise asyncio.CancelledError
        await _upload_result(task, path, started, "Leech (qBittorrent)")


async def _start_task(message, kind, source, quality=None, custom_name=None):
    gid = f"zx{uuid.uuid4().hex[:7]}"
    folder = os.path.abspath(os.path.join("downloads", gid))
    status_msg = await message.reply_text(
        f"◈ <b>{ZxConfig.BOT_HEADER_TEXT}</b>\n────────────────────────\n"
        f"┌ Stage : Initializing {kind}\n├ GID : <code>{gid}</code>\n└ Stop : /cancel_{gid}",
        reply_markup=_buttons(gid))
    task = {"gid": gid, "folder": folder, "message": status_msg, "source_message": message,
            "text": "Initializing...", "cancelled": False, "done": False}
    TASKS[gid] = task
    refresher = asyncio.create_task(_auto_refresh(task))
    try:
        if kind == "yt-dlp":
            await _run_ytdlp(task, source, quality, custom_name)
        else:
            await _run_qbt(task, source, custom_name)
        try:
            await status_msg.delete()
        except Exception:
            pass
        await message.reply_text(f"◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗧𝗮𝘀𝗸 Completed</b>\n────────────────────────\n└ GID : <code>{gid}</code>")
    except asyncio.CancelledError:
        await message.reply_text(f"◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗧𝗮𝘀𝗸 Cancelled</b>\n└ GID : <code>{gid}</code>")
        try:
            await status_msg.delete()
        except Exception:
            pass
    except Exception as exc:
        LOGGER.exception("Advanced leech failed")
        try:
            await status_msg.edit_text(f"◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗧𝗮𝘀𝗸 Failed</b>\n────────────────────────\n└ Reason : <code>{str(exc)[:700]}</code>")
        except Exception:
            pass
    finally:
        task["done"] = True
        refresher.cancel()
        TASKS.pop(gid, None)
        if os.path.isdir(folder):
            shutil.rmtree(folder, ignore_errors=True)


def load_advanced_leech_handlers():
    bot = ZxClient.bot
    suffix = ZxConfig.CMD_SUFFIX

    @bot.on_callback_query(filters.regex(r"^adv_refresh_"))
    async def adv_refresh(_, query):
        gid = query.data.removeprefix("adv_refresh_")
        task = TASKS.get(gid)
        if not task:
            return await query.answer("Task is no longer active", show_alert=True)
        try:
            await query.message.edit_text(task.get("text", "Working..."), reply_markup=_buttons(gid))
        except Exception:
            pass
        await query.answer("Status refreshed")

    @bot.on_callback_query(filters.regex(r"^adv_cancel_"))
    async def adv_cancel(_, query):
        gid = query.data.removeprefix("adv_cancel_")
        task = TASKS.get(gid)
        if task:
            task["cancelled"] = True
            if task.get("torrent_hash") and QBT_CLIENT:
                try:
                    await asyncio.to_thread(QBT_CLIENT.torrents_delete, torrent_hashes=task["torrent_hash"], delete_files=True)
                except Exception:
                    pass
            await query.answer("Cancellation requested")
        else:
            await query.answer("Task already finished", show_alert=True)

    @bot.on_message(filters.regex(r"^/cancel_([a-zA-Z0-9]+)"))
    async def adv_cancel_cmd(_, message):
        gid = message.matches[0].group(1)
        task = TASKS.get(gid)
        if task:
            task["cancelled"] = True
            if task.get("torrent_hash") and QBT_CLIENT:
                try:
                    await asyncio.to_thread(QBT_CLIENT.torrents_delete, torrent_hashes=task["torrent_hash"], delete_files=True)
                except Exception:
                    pass
            await message.reply_text(f"Cancellation requested for <code>{gid}</code>")

    @bot.on_message(filters.command([f"ytdlleech{suffix}"]))
    async def ytdl_command(_, message):
        if not is_authorized(message):
            return await message.reply_text("Unauthorized user/chat.")
        if ZxConfig.DISABLE_LEECH or ZxConfig.DISABLE_YTDLP:
            return await message.reply_text("yt-dlp leech is disabled by owner.")
        args = message.text.split(maxsplit=1)
        if len(args) < 2:
            return await message.reply_text(f"Usage: <code>/ytdlleech{suffix} M3U8_URL [-n filename.mkv]</code>")
        raw = args[1].strip()
        custom = None
        match = re.search(r"\s+-n\s+(.+)$", raw)
        if match:
            custom = match.group(1).strip()
            raw = raw[:match.start()].strip()
        if not raw.startswith(("http://", "https://")):
            return await message.reply_text("Please provide a valid HTTP/HTTPS M3U8 URL.")
        try:
            info = await asyncio.to_thread(lambda: yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True}).extract_info(raw, download=False))
            formats = info.get("formats") or []
            heights = sorted({int(f.get("height")) for f in formats if f.get("height")}, reverse=True)
            if not heights:
                heights = [0]
            token = uuid.uuid4().hex[:8]
            PENDING_YTDL[token] = (message, raw, custom, time.time())
            rows = []
            for h in heights[:8]:
                label = f"{h}p" if h else "Best available"
                fmt = f"bestvideo[height<={h}]+bestaudio/best[height<={h}]" if h else "best"
                rows.append([InlineKeyboardButton(label, callback_data=f"adv_quality_{token}_{h}")])
            await message.reply_text(f"◈ <b>Choose video quality</b>\n└ <code>{info.get('title','M3U8 stream')[:100]}</code>",
                                     reply_markup=InlineKeyboardMarkup(rows))
        except Exception as exc:
            await message.reply_text(f"Could not read stream formats: <code>{str(exc)[:500]}</code>")

    @bot.on_callback_query(filters.regex(r"^adv_quality_"))
    async def quality_callback(_, query):
        bits = query.data.split("_")
        token, height = bits[2], int(bits[3])
        pending = PENDING_YTDL.pop(token, None)
        if not pending:
            return await query.answer("Selection expired. Send the command again.", show_alert=True)
        source_message, url, custom, created = pending
        if time.time() - created > 600:
            return await query.answer("Selection expired", show_alert=True)
        quality = f"bestvideo[height<={height}]+bestaudio/best[height<={height}]" if height else "best"
        await query.answer(f"Starting {height or 'best'} quality")
        try:
            await query.message.edit_text(f"Quality selected: {height or 'Best available'}\nStarting task...")
        except Exception:
            pass
        asyncio.create_task(_start_task(source_message, "yt-dlp", url, quality, custom))

    @bot.on_message(filters.command([f"qbleech{suffix}"]))
    async def qb_command(_, message):
        if not is_authorized(message):
            return await message.reply_text("Unauthorized user/chat.")
        if ZxConfig.DISABLE_LEECH or ZxConfig.DISABLE_TORRENTS:
            return await message.reply_text("Torrent leech is disabled by owner.")
        args = message.text.split(maxsplit=1)
        if len(args) < 2:
            return await message.reply_text(f"Usage: <code>/qbleech{suffix} MAGNET_LINK_OR_TORRENT_URL [-n filename]</code>")
        raw = args[1].strip()
        custom = None
        match = re.search(r"\s+-n\s+(.+)$", raw)
        if match:
            custom = match.group(1).strip()
            raw = raw[:match.start()].strip()
        if not (raw.startswith("magnet:?") or raw.startswith("http://") or raw.startswith("https://")):
            return await message.reply_text("Provide a valid magnet link or torrent URL.")
        asyncio.create_task(_start_task(message, "qBittorrent", raw, custom_name=custom))
