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
from bot.core.zx_client import ZxClient
from bot.helper.utils import format_size, format_time, get_progress_bar

ACTIVE_TASKS = {}

def sanitize_filename(name: str, fallback: str) -> str:
    name = re.sub(r'[\\/*?:"<>|]', "_", name).strip()
    if not name:
        return fallback
    if len(name) > 100:
        base, ext = os.path.splitext(name)
        name = base[:90] + ext[:10]
    return name

def load_leech_handlers():
    bot = ZxClient.bot
    suffix = ZxConfig.CMD_SUFFIX

    @bot.on_callback_query(filters.regex(r"^zx_cancel_"))
    async def cancel_callback(_, query):
        task_id = query.data.replace("zx_cancel_", "")
        if task_id in ACTIVE_TASKS:
            ACTIVE_TASKS[task_id]["cancelled"] = True
            await query.answer("Cancelling task...", show_alert=False)
        else:
            await query.answer("Task already finished or invalid!", show_alert=True)

    @bot.on_message(filters.command([f"leech{suffix}"]))
    async def leech_cmd(_, message):
        user_mention = message.from_user.mention if message.from_user else "User"
        args = message.text.split(maxsplit=1)

        if len(args) < 2 or not args[1].startswith(("http://", "https://")):
            err_text = (
                "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗦𝘆𝘀𝘁𝗲𝗺 𝗡𝗼𝘁𝗶𝗰𝗲</b>\n"
                "────────────────────────\n"
                "┌ Status : Invalid Request\n"
                "├ Reason : No valid HTTP/HTTPS link provided\n"
                f"└ Usage  : <code>/leech{suffix} https://example.com</code>"
            )
            return await message.reply_text(err_text)

        url = args[1].strip()
        task_id = uuid.uuid4().hex[:6]
        ACTIVE_TASKS[task_id] = {"cancelled": False}

        dl_dir = os.path.join("downloads", task_id)
        os.makedirs(dl_dir, exist_ok=True)

        status_msg = await message.reply_text(
            "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗖𝗹𝗼𝘂𝗱 𝗘𝗻𝗴𝗶𝗻𝗲</b>\n"
            "────────────────────────\n"
            "┌ Status : Initializing Direct Link...\n"
            f"└ User   : {user_mention}"
        )

        cancel_btn = InlineKeyboardMarkup(
            [[InlineKeyboardButton("Cancel", callback_data=f"zx_cancel_{task_id}")]]
        )

        start_time = time.time()
        file_path = None
        raw_url_name = unquote(url.split("/")[-1].split("?")[0])
        file_name = sanitize_filename(raw_url_name, f"zx_file_{task_id}")

        try:
            # 1. Downloading Stage
            async with aiohttp.ClientSession() as session:
                async with session.get(url) as resp:
                    if resp.status != 200:
                        raise Exception(f"HTTP Error {resp.status}")

                    cd = resp.headers.get("Content-Disposition", "")
                    if "filename=" in cd:
                        match = re.findall(r'filename\*?=(?:UTF-8\'\')?["\']?([^"\';]+)', cd, flags=re.IGNORECASE)
                        if match:
                            file_name = sanitize_filename(unquote(match[0]), file_name)

                    total_size = int(resp.headers.get("Content-Length", 0))
                    file_path = os.path.join(dl_dir, file_name)
                    downloaded = 0
                    last_update = time.time()

                    with open(file_path, "wb") as f:
                        async for chunk in resp.content.iter_chunked(1024 * 512):
                            if ACTIVE_TASKS.get(task_id, {}).get("cancelled"):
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
                                    f"└ User    : {user_mention}\n\n"
                                    "────────────────────────\n"
                                    f"• CPU : {cpu}% | RAM : {ram}% | FREE : {free_disk}"
                                )
                                try:
                                    await status_msg.edit_text(status_text, reply_markup=cancel_btn)
                                except Exception:
                                    pass
                                last_update = now

            # 2. Uploading Stage
            up_start = time.time()
            last_up_update = time.time()

            async def upload_progress(current, total):
                nonlocal last_up_update
                if ACTIVE_TASKS.get(task_id, {}).get("cancelled"):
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
                        f"┌ <code>{file_name}</code>\n"
                        f"├ [{bar}] {pct:.2f}%\n"
                        "├ Status  : Uploading to Telegram\n"
                        f"├ Size    : {format_size(current)} / {format_size(total)}\n"
                        f"├ Speed   : {format_size(speed)}/s | ETA: {format_time(eta)}\n"
                        f"└ User    : {user_mention}"
                    )
                    try:
                        await status_msg.edit_text(status_text, reply_markup=cancel_btn)
                    except Exception:
                        pass
                    last_up_update = now

            final_size = os.path.getsize(file_path)
            caption = (
                "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗧𝗮𝘀𝗸 𝗖𝗼𝗺𝗽𝗹𝗲𝘁𝗲𝗱</b>\n"
                "────────────────────────\n"
                f"┌ Name  : <code>{file_name}</code>\n"
                f"├ Size  : {format_size(final_size)}\n"
                "├ Mode  : Leech (Telegram)\n"
                f"├ Time  : {format_time(time.time() - start_time)}\n"
                f"└ User  : {user_mention}"
            )

            await message.reply_document(
                document=file_path,
                caption=caption,
                progress=upload_progress,
            )
            await status_msg.delete()

        except Exception as e:
            err_str = str(e)
            if ACTIVE_TASKS.get(task_id, {}).get("cancelled") or "Stopped" in err_str:
                cancel_text = (
                    "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗧𝗮𝘀𝗸 𝗖𝗮𝗻𝗰𝗲𝗹𝗹𝗲𝗱</b>\n"
                    "────────────────────────\n"
                    f"┌ Name   : <code>{file_name}</code>\n"
                    "├ Stage  : Stopped by User\n"
                    f"└ User   : {user_mention}"
                )
                await status_msg.edit_text(cancel_text)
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
            ACTIVE_TASKS.pop(task_id, None)
            if os.path.exists(dl_dir):
                shutil.rmtree(dl_dir, ignore_errors=True)
