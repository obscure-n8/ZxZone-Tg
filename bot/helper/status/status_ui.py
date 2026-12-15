"""Rendering of the unified status message. State lives in status_manager."""
import html
import math
import shutil
import time

import psutil
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton

from bot import bot_start_time
from bot.helper.status.package_stats import task_engine_label
from bot.helper.common.utils import format_size, format_time

STATUS_LIMIT = 3  # tasks per page
_NAME_LIMIT = 120  # keeps a full page well under Telegram's 4096 characters
_BAR_LENGTH = 12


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


def progress_bar(pct: float) -> str:
    filled = max(0, min(_BAR_LENGTH, int(pct * _BAR_LENGTH // 100)))
    return "⬤" * filled + "○" * (_BAR_LENGTH - filled)


def _task_block(number: int, task: dict, now: float) -> str:
    pct = max(0.0, min(100.0, float(task.get("pct") or 0)))
    name = str(task.get("file_name") or "Preparing task")
    if len(name) > _NAME_LIMIT:
        name = name[:_NAME_LIMIT - 1] + "…"
    mode = (
        "GDrive" if task.get("destination") == "gdrive"
        else "Cloud Link" if task.get("destination") == "clink"
        else "Leech"
    )
    past = format_time(now - task.get("started_at", now))

    lines = [
        f"{number}. <code>{html.escape(name)}</code>",
        f"╭ [{progress_bar(pct)}] {pct:.2f}%",
        f"├ Status   : {html.escape(str(task.get('stage', 'Initializing')))}....",
        f"├ Done     : {task.get('done_size', '0.00 B')}",
        f"├ Total    : {task.get('total_size', 'Unknown')}",
        f"├ Speed    : {task.get('speed', '0.00 B')}/s",
        f"├ ETA      : {task.get('eta', '0s')}",
        f"├ Past     : {past}",
    ]
    if task.get("is_torrent"):
        seeders, leechers = task.get("seeders"), task.get("leechers")
        lines.append(
            f"├ Seeders  : {0 if seeders is None else seeders} | "
            f"Leechers : {0 if leechers is None else leechers}"
        )
    lines += [
        f"├ Engine   : {html.escape(task_engine_label(task))}",
        f"├ User     : {task.get('user_mention', 'User')}",
        f"├ Mode     : #{mode}",
        f"╰ Cancel : /cancel_{task['gid']}",
    ]
    return "\n".join(lines) + "\n\n"


def build_status_text(tasks: list, page: int) -> str:
    """Render one page (0-based) of a chat's tasks. Numbering continues across pages."""
    first, now = page * STATUS_LIMIT, time.time()
    cards = "".join(
        _task_block(number, task, now)
        for number, task in enumerate(tasks[first:first + STATUS_LIMIT], start=first + 1)
    )
    try:
        free_disk = format_size(shutil.disk_usage(".").free)
    except OSError:
        free_disk = "N/A"
    return (
        f"{cards}"
        "⌬ <b>Bot Stats</b>\n\n"
        f"◈ Cpu: {psutil.cpu_percent()}% | Ram: {psutil.virtual_memory().percent}%\n"
        f"◈ Free: {free_disk} | Up: {format_uptime()}"
    )


def status_keyboard(page: int, pages: int) -> InlineKeyboardMarkup:
    refresh = InlineKeyboardButton("Refresh", callback_data="zx_status_refresh")
    if pages <= 1:
        return InlineKeyboardMarkup([[refresh]])
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("◁ Previous", callback_data="zx_status_prev"),
            InlineKeyboardButton("Next ▷", callback_data="zx_status_next"),
        ],
        [
            refresh,
            InlineKeyboardButton(f"Page: {page + 1}/{pages}", callback_data="zx_status_page"),
        ],
    ])
