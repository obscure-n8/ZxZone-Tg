import shutil
import time

import psutil

from bot import bot_start_time
from bot.helper.utils import format_size, format_time, get_progress_bar


def format_uptime():
    seconds = max(0, int(time.time() - bot_start_time))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours}h{minutes}m{seconds}s"
    if minutes:
        return f"{minutes}m{seconds}s"
    return f"{seconds}s"


def build_status_text(
    *,
    file_name,
    pct,
    stage_status,
    done_size,
    total_size,
    speed,
    eta,
    engine_name,
    user_mention,
    gid,
):
    pct = max(0.0, min(100.0, float(pct or 0)))
    bar = get_progress_bar(pct)
    cpu = psutil.cpu_percent()
    ram = psutil.virtual_memory().percent
    try:
        free_disk = format_size(shutil.disk_usage(".").free)
    except OSError:
        free_disk = "N/A"
    return (
        "◈ <b>ZxZone Cloud Engine</b>\n"
        "────────────────────────\n"
        f"1. <code>{file_name}</code>\n"
        f"┌ [{bar}] {pct:.2f}%\n"
        f"├ Status  : {stage_status}\n"
        f"├ Size    : {done_size} / {total_size}\n"
        f"├ Speed   : {speed}/s | ETA: {eta}\n"
        f"├ Engine  : {engine_name} | User: {user_mention}\n"
        f"└ Stop    : /cancel_{gid}\n\n"
        "────────────────────────\n"
        f"• CPU : {cpu}% | RAM : {ram}% | FREE : {free_disk}\n"
        f"• UPTIME: {format_uptime()}"
    )


def status_keyboard(gid):
    from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("Refresh", callback_data=f"zx_refresh_{gid}")]]
    )
