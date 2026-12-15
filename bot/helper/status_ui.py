"""Rendering of the unified status message. State lives in status_manager."""
import html
import math
import shutil
import time

import psutil
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton

from bot import bot_start_time
from bot.helper.utils import format_size, get_progress_bar
from bot.helper.package_stats import version_label

STATUS_LIMIT = 3  # tasks per page
_NAME_LIMIT = 120  # keeps a full page well under Telegram's 4096 characters
_LINE = "────────────────────────\n"


def format_uptime():
    seconds = max(0, int(time.time() - bot_start_time))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours}h{minutes}m{seconds}s"
    if minutes:
        return f"{minutes}m{seconds}s"
    return f"{seconds}s"


def page_count(total_tasks: int) -> int:
    return max(1, math.ceil(total_tasks / STATUS_LIMIT))


def _task_block(number: int, task: dict) -> str:
    pct = max(0.0, min(100.0, float(task.get("pct") or 0)))
    name = str(task.get("file_name") or "Preparing task")
    if len(name) > _NAME_LIMIT:
        name = name[:_NAME_LIMIT - 1] + "…"
    return (
        f"{number}. <code>{html.escape(name)}</code>\n"
        f"┌ [{get_progress_bar(pct)}] {pct:.2f}%\n"
        f"├ Status  : {task.get('stage', 'Initializing')}\n"
        f"├ Size    : {task.get('done_size', '0 B')} / {task.get('total_size', 'Unknown')}\n"
        f"├ Speed   : {task.get('speed', '0 B')}/s | ETA: {task.get('eta', 'Calculating')}\n"
        f"├ Engine  : {version_label(task.get('engine_name', 'Direct'))} | User: {task.get('user_mention', 'User')}\n"
        f"└ Stop    : /cancel_{task['gid']}\n\n"
    )


def build_status_text(tasks: list, page: int) -> str:
    """Render one page (0-based) of a chat's tasks. Numbering continues across pages."""
    first = page * STATUS_LIMIT
    blocks = "".join(
        _task_block(number, task)
        for number, task in enumerate(tasks[first:first + STATUS_LIMIT], start=first + 1)
    )
    try:
        free_disk = format_size(shutil.disk_usage(".").free)
    except OSError:
        free_disk = "N/A"
    return (
        "◈ <b>ZxZone Cloud Engine</b>\n"
        f"{_LINE}{blocks}{_LINE}"
        f"• TASKS: {len(tasks)}\n"
        f"• CPU : {psutil.cpu_percent()}% | RAM : {psutil.virtual_memory().percent}% | FREE : {free_disk}\n"
        f"• UPTIME: {format_uptime()}"
    )


def status_keyboard(page: int, pages: int) -> InlineKeyboardMarkup:
    refresh = InlineKeyboardButton("🔄 Refresh", callback_data="zx_status_refresh")
    if pages <= 1:
        return InlineKeyboardMarkup([[refresh]])
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⬅️ Previous", callback_data="zx_status_prev"),
            InlineKeyboardButton("Next ➡️", callback_data="zx_status_next"),
        ],
        [
            refresh,
            InlineKeyboardButton(f"Page: {page + 1}/{pages}", callback_data="zx_status_page"),
        ],
    ])
