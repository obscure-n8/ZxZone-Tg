import os
import re
import time
import uuid
import shutil
import asyncio
import aiohttp
import psutil
from urllib.parse import unquote
from wzgram import filters
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton
from bot import LOGGER
from bot.core.config_manager import ZxConfig
from bot.core.db_manager import DbManager
from bot.core.zx_client import ZxClient
from bot.helper.utils import format_size, format_time, get_progress_bar
from bot.helper.security import is_authorized, check_storage_and_limit
from bot.helper.media_utils import is_video, is_audio, get_media_info, take_thumbnail, split_file, split_video_media
from bot.modules.user_settings import THUMB_DIR

ACTIVE_TASKS = {}

async def _auto_refresh_status(gid: str, status_msg):
    """Refresh the visible status every 10 seconds, even between progress hooks."""
    while gid in ACTIVE_TASKS:
        await asyncio.sleep(10)
        task = ACTIVE_TASKS.get(gid)
        if not task or task.get("cancelled"):
            return
        text = task.get("last_text")
        if text:
            try:
                await status_msg.edit_text(text, reply_markup=get_status_buttons(gid))
            except Exception:
                pass


def sanitize_filename(name: str, fallback: str) -> str:
    name = re.sub(r'[\\/*?:"<>|]', "_", name).strip()
    if not name:
        return fallback
    if len(name) > 100:
        base, ext = os.path.splitext(name)
        name = base[:90] + ext[:10]
    return name

def apply_user_affixes(name: str, user_data: dict) -> str:
    base, ext = os.path.splitext(name)
    raw_prefix = user_data.get("file_prefix") if user_data.get("file_prefix") is not None else ZxConfig.FILE_PREFIX
    raw_suffix = user_data.get("file_suffix") if user_data.get("file_suffix") is not None else ZxConfig.FILE_SUFFIX

    prefix = f"{raw_prefix} " if raw_prefix else ""
    suffix = f" {raw_suffix}" if raw_suffix else ""
    return f"{prefix}{base}{suffix}{ext}".strip()

def get_status_buttons(gid: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("Refresh", callback_data=f"zx_refresh_{gid}"),
            InlineKeyboardButton("Cancel", callback_data=f"zx_cancel_{gid}"),
        ]
    ])

def load_leech_handlers():
    bot = ZxClient.bot
    suffix = ZxConfig.CMD_SUFFIX

    @bot.on_callback_query(filters.regex(r"^zx_refresh_"))
    async def refresh_callback(_, query):
        gid = query.data.replace("zx_refresh_", "")
        task = ACTIVE_TASKS.get(gid)
        if not task:
            return await query.answer("Task already finished or cancelled!", show_alert=True)
        latest_text = task.get("last_text")
        if latest_text:
            try:
                await query.message.edit_text(latest_text, reply_markup=get_status_buttons(gid))
            except Exception:
                pass
        await query.answer("Status refreshed!")

    @bot.on_callback_query(filters.regex(r"^zx_cancel_"))
    async def cancel_callback(_, query):
        gid = query.data.replace("zx_cancel_", "")
        task = ACTIVE_TASKS.get(gid)
        if task:
            task["cancelled"] = True
            runner = task.get("runner")
            if runner and runner is not asyncio.current_task():
                runner.cancel()
            await query.answer(f"Cancelling task {gid}...", show_alert=False)
        else:
            await query.answer("Task already finished or stopped!", show_alert=False)

        try:
            await query.message.delete()
        except Exception:
            pass

    @bot.on_message(filters.regex(r"^/cancel_([a-zA-Z0-9]+)"))
    async def cancel_gid_cmd(_, message):
        gid = message.matches[0].group(1)
        if gid in ACTIVE_TASKS:
            ACTIVE_TASKS[gid]["cancelled"] = True
            runner = ACTIVE_TASKS[gid].get("runner")
            if runner and runner is not asyncio.current_task():
                runner.cancel()
            try:
                await message.delete()
            except Exception:
                pass
        else:
            await message.reply_text(
                "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗦𝘆𝘀𝘁𝗲𝗺 𝗡𝗼𝘁𝗶𝗰𝗲</b>\n"
                "────────────────────────\n"
                f"└ Task <code>{gid}</code> is already finished or stopped."
            )

    @bot.on_message(filters.command([f"leech{suffix}"]))
    async def leech_cmd(_, message):
        if not is_authorized(message):
            return await message.reply_text(
                "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗔𝗰𝗰𝗲𝘀𝘀 𝗗𝗲𝗻𝗶𝗲𝗱</b>\n"
                "────────────────────────\n"
                "┌ Status : Unauthorized User / Chat\n"
                "└ Action : Contact owner for access"
            )

        if ZxConfig.DISABLE_LEECH:
            return await message.reply_text(
                "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗦𝘆𝘀𝘁𝗲𝗺 𝗡𝗼𝘁𝗶𝗰𝗲</b>\n"
                "────────────────────────\n"
                "└ Leech feature is currently disabled by Owner."
            )

        uid = message.from_user.id if message.from_user else 0
        user_mention = message.from_user.mention if message.from_user else "User"
        user_data = DbManager.get_user_data(uid)

        raw_text = message.text.split(maxsplit=1)
        if len(raw_text) < 2:
            return await message.reply_text(
                "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗦𝘆𝘀𝘁𝗲𝗺 𝗡𝗼𝘁𝗶𝗰𝗲</b>\n"
                "────────────────────────\n"
                "┌ Status : Invalid Request\n"
                f"├ Usage  : <code>/leech{suffix} https://link.com</code>\n"
                f"└ Rename : <code>/leech{suffix} https://link.com -n NewName.mp4</code>"
            )

        cmd_body = raw_text[1].strip()
        custom_name = None
        if " -n " in cmd_body:
            url_part, name_part = cmd_body.split(" -n ", maxsplit=1)
            url = url_part.strip()
            custom_name = name_part.strip()
        else:
            url = cmd_body

        if not url.startswith(("http://", "https://")):
            return await message.reply_text(
                "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗦𝘆𝘀𝘁𝗲𝗺 𝗡𝗼𝘁𝗶𝗰𝗲</b>\n"
                "────────────────────────\n"
                "└ Invalid HTTP/HTTPS URL provided."
            )

        gid = f"zx{uuid.uuid4().hex[:6]}"
        ACTIVE_TASKS[gid] = {"cancelled": False, "last_text": "", "runner": asyncio.current_task()}

        dl_dir = os.path.join("downloads", gid)
        os.makedirs(dl_dir, exist_ok=True)

        init_text = (
            "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗖𝗹𝗼𝘂𝗱 𝗘𝗻𝗴𝗶𝗻𝗲</b>\n"
            "────────────────────────\n"
            "┌ Status : Initializing Direct Link...\n"
            f"├ GID    : <code>{gid}</code>\n"
            f"├ User   : {user_mention}\n"
            f"└ Stop   : /cancel_{gid}"
        )
        ACTIVE_TASKS[gid]["last_text"] = init_text
        status_msg = await message.reply_text(init_text, reply_markup=get_status_buttons(gid))

        auto_refresh_task = asyncio.create_task(_auto_refresh_status(gid, status_msg))
        start_time = time.time()
        raw_url_name = unquote(url.split("/")[-1].split("?")[0])
        file_name = sanitize_filename(custom_name or raw_url_name, f"zx_file_{gid}")

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url) as resp:
                    if resp.status != 200:
                        raise Exception(f"HTTP Error {resp.status}")

                    if not custom_name:
                        cd = resp.headers.get("Content-Disposition", "")
                        if "filename=" in cd:
                            match = re.findall(r'filename\*?=(?:UTF-8\'\')?["\']?([^"\';]+)', cd, flags=re.IGNORECASE)
                            if match:
                                file_name = sanitize_filename(unquote(match[0]), file_name)

                    total_size = int(resp.headers.get("Content-Length", 0))
                    ok, reason = check_storage_and_limit(total_size, ZxConfig.DIRECT_LIMIT)
                    if not ok:
                        raise Exception(reason)

                    file_name = apply_user_affixes(file_name, user_data)
                    file_path = os.path.join(dl_dir, file_name)
                    downloaded = 0
                    last_update = time.time()

                    with open(file_path, "wb") as f:
                        async for chunk in resp.content.iter_chunked(1024 * 512):
                            if ACTIVE_TASKS.get(gid, {}).get("cancelled"):
                                raise asyncio.CancelledError("Stopped during Downloading")

                            f.write(chunk)
                            downloaded += len(chunk)

                            now = time.time()
                            if now - last_update >= ZxConfig.STATUS_REFRESH_SEC:
                                elapsed = now - start_time
                                speed = downloaded / elapsed if elapsed > 0 else 0
                                pct = (downloaded / total_size * 100) if total_size > 0 else 0
                                eta = ((total_size - downloaded) / speed) if (total_size > 0 and speed > 0) else 0
                                bar = get_progress_bar(pct)

                                cpu = psutil.cpu_percent()
                                ram = psutil.virtual_memory().percent
                                free_disk = format_size(shutil.disk_usage(".").free)

                                status_text = (
                                    f"◈ <b>{ZxConfig.BOT_HEADER_TEXT}</b>\n"
                                    "────────────────────────\n"
                                    f"┌ <code>{file_name}</code>\n"
                                    f"├ [{bar}] {pct:.2f}%\n"
                                    "├ Status  : Downloading\n"
                                    f"├ Size    : {format_size(downloaded)} / {format_size(total_size)}\n"
                                    f"├ Speed   : {format_size(speed)}/s | ETA: {format_time(eta)}\n"
                                    f"├ Engine  : Direct | User: {user_mention}\n"
                                    f"└ Stop    : /cancel_{gid}\n\n"
                                    "────────────────────────\n"
                                    f"• CPU : {cpu}% | RAM : {ram}% | FREE : {free_disk}"
                                )
                                ACTIVE_TASKS[gid]["last_text"] = status_text
                                try:
                                    await status_msg.edit_text(status_text, reply_markup=get_status_buttons(gid))
                                except Exception:
                                    pass
                                last_update = now

            # Split handling
            safe_bot_limit = 2097152000
            max_allowed = ZxClient.MAX_SPLIT_SIZE if ZxClient.IS_PREMIUM_USER else safe_bot_limit
            user_split = user_data.get("split_size", ZxConfig.DEFAULT_SPLIT_SIZE)
            split_limit = min(user_split, max_allowed)
            equal_splits = user_data.get("equal_splits", ZxConfig.EQUAL_PARTS)

            as_media = user_data.get("upload_as_media", ZxConfig.UPLOAD_AS_MEDIA)
            if as_media and is_video(file_path) and os.path.getsize(file_path) > split_limit:
                ACTIVE_TASKS[gid]["last_text"] = (
                    f"◈ <b>{ZxConfig.BOT_HEADER_TEXT}</b>\n"
                    "────────────────────────\n"
                    f"┌ <code>{file_name}</code>\n"
                    "├ Status : Preparing playable media parts\n"
                    f"└ GID : <code>{gid}</code>"
                )
                await status_msg.edit_text(ACTIVE_TASKS[gid]["last_text"], reply_markup=get_status_buttons(gid))
                files_to_upload = await split_video_media(file_path, split_limit)
            else:
                files_to_upload = await split_file(file_path, split_limit, equal_splits)
            total_parts = len(files_to_upload)

            uploader_client = ZxClient.user if (ZxConfig.USER_TRANSMISSION and ZxClient.user) else ZxClient.bot

            user_dest = user_data.get("leech_dest", "Current Chat")
            if str(user_dest).lstrip("-").isdigit():
                target_chat = int(user_dest)
            elif str(ZxConfig.EL_CHANNEL).lstrip("-").isdigit():
                target_chat = int(ZxConfig.EL_CHANNEL)
            else:
                target_chat = message.chat.id

            user_thumb_file = os.path.join(THUMB_DIR, f"{uid}.jpg")
            custom_thumb = user_thumb_file if os.path.exists(user_thumb_file) else None

            for idx, part_path in enumerate(files_to_upload, start=1):
                part_name = os.path.basename(part_path)
                up_start = time.time()
                last_up_update = time.time()

                async def upload_progress(current, total):
                    nonlocal last_up_update
                    if ACTIVE_TASKS.get(gid, {}).get("cancelled"):
                        raise Exception("Stopped during Uploading")

                    now = time.time()
                    if now - last_up_update >= ZxConfig.STATUS_REFRESH_SEC:
                        elapsed = now - up_start
                        speed = current / elapsed if elapsed > 0 else 0
                        pct = (current / total * 100) if total > 0 else 0
                        eta = ((total - current) / speed) if speed > 0 else 0
                        bar = get_progress_bar(pct)

                        status_text = (
                            f"◈ <b>{ZxConfig.BOT_HEADER_TEXT}</b>\n"
                            "────────────────────────\n"
                            f"┌ <code>{part_name}</code>\n"
                            f"├ [{bar}] {pct:.2f}%\n"
                            f"├ Status  : Uploading ({idx}/{total_parts})\n"
                            f"├ Size    : {format_size(current)} / {format_size(total)}\n"
                            f"├ Speed   : {format_size(speed)}/s | ETA: {format_time(eta)}\n"
                            f"├ Engine  : Telegram | User: {user_mention}\n"
                            f"└ Stop    : /cancel_{gid}"
                        )
                        ACTIVE_TASKS[gid]["last_text"] = status_text
                        try:
                            await status_msg.edit_text(status_text, reply_markup=get_status_buttons(gid))
                        except Exception:
                            pass
                        last_up_update = now

                part_size = os.path.getsize(part_path)
                caption = (
                    "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗧𝗮𝘀𝗸 𝗖𝗼𝗺𝗽𝗹𝗲𝘁𝗲𝗱</b>\n"
                    "────────────────────────\n"
                    f"┌ Name  : <code>{part_name}</code>\n"
                    f"├ Size  : {format_size(part_size)}\n"
                    "├ Mode  : Leech (Telegram)\n"
                    f"├ Time  : {format_time(time.time() - start_time)}\n"
                    f"└ User  : {user_mention}"
                )

                if as_media and is_video(part_path):
                    dur, w, h = await get_media_info(part_path)
                    thumb = custom_thumb or await take_thumbnail(part_path, dl_dir, dur)
                    await uploader_client.send_video(
                        chat_id=target_chat,
                        video=part_path,
                        caption=caption,
                        duration=dur,
                        width=w,
                        height=h,
                        thumb=thumb,
                        supports_streaming=True,
                        progress=upload_progress,
                    )
                elif as_media and is_audio(part_path):
                    await uploader_client.send_audio(
                        chat_id=target_chat,
                        audio=part_path,
                        caption=caption,
                        thumb=custom_thumb,
                        progress=upload_progress,
                    )
                else:
                    await uploader_client.send_document(
                        chat_id=target_chat,
                        document=part_path,
                        caption=caption,
                        thumb=custom_thumb,
                        progress=upload_progress,
                    )

            await status_msg.delete()

        except asyncio.CancelledError:
            try:
                await status_msg.delete()
            except Exception:
                pass
            cancel_text = (
                "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗧𝗮𝘀𝗸 𝗖𝗮𝗻𝗰𝗲𝗹𝗹𝗲𝗱</b>\n"
                "────────────────────────\n"
                f"┌ Name : <code>{file_name}</code>\n"
                f"├ GID : <code>{gid}</code>\n"
                "├ Stage : Removed from Status\n"
                f"└ User : {user_mention}"
            )
            try:
                await message.reply_text(cancel_text)
            except Exception:
                pass
        except Exception as e:
            err_str = str(e)
            if ACTIVE_TASKS.get(gid, {}).get("cancelled") or "Stopped" in err_str:
                try:
                    await status_msg.delete()
                except Exception:
                    pass
                cancel_text = (
                    "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗧𝗮𝘀𝗸 𝗖𝗮𝗻𝗰𝗲𝗹𝗹𝗲𝗱</b>\n"
                    "────────────────────────\n"
                    f"┌ Name   : <code>{file_name}</code>\n"
                    f"├ GID    : <code>{gid}</code>\n"
                    "├ Stage  : Removed from Status\n"
                    f"└ User   : {user_mention}"
                )
                await message.reply_text(cancel_text)
            else:
                LOGGER.error(f"Leech Error: {err_str}")
                fail_text = (
                    "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗧𝗮𝘀𝗸 𝗙𝗮𝗶𝗹𝗲𝗱</b>\n"
                    "────────────────────────\n"
                    f"┌ Name   : <code>{file_name}</code>\n"
                    "├ Stage  : Processing / Transfer\n"
                    f"├ Reason : <code>{err_str}</code>\n"
                    f"└ User   : {user_mention}"
                )
                await status_msg.edit_text(fail_text)

        finally:
            if 'auto_refresh_task' in locals():
                auto_refresh_task.cancel()
            ACTIVE_TASKS.pop(gid, None)
            if os.path.exists(dl_dir):
                shutil.rmtree(dl_dir, ignore_errors=True)
