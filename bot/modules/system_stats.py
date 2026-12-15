"""/stats and /status commands."""
import asyncio
import html
import shutil
import time

import psutil
from wzgram import filters
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton

from bot import bot_start_time
from bot.core.config_manager import ZxConfig
from bot.core.zx_client import ZxClient
from bot.helper.status import status_manager
from bot.helper.status.package_stats import package_stats_text, task_engine_label, task_limits_text
from bot.helper.common.utils import format_size, format_time
from bot.helper.security.security import is_authorized


def _stats_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Pkgs Stats", callback_data="zx_stats_pkgs")],
        [InlineKeyboardButton("Tasks limit", callback_data="zx_stats_limits")],
        [InlineKeyboardButton("Close", callback_data="zx_stats_close")],
    ])


def _system_status_text(chat_id=None):
    try:
        free_disk = format_size(shutil.disk_usage(".").free)
    except OSError:
        free_disk = "N/A"
    uptime = format_time(time.time() - bot_start_time)
    memory = psutil.virtual_memory()
    tasks = (
        status_manager.chat_tasks(chat_id)
        if chat_id is not None
        else list(status_manager.TASKS.values())
    )
    lines = [
        "◈ <b>ZxZone System Status</b>",
        "────────────────────────",
        f"├ <b>Uptime:</b> <code>{uptime}</code>",
        f"├ <b>CPU:</b> <code>{psutil.cpu_percent(interval=0.15)}%</code>",
        f"├ <b>RAM:</b> <code>{memory.percent}% ({format_size(memory.used)} / {format_size(memory.total)})</code>",
        f"├ <b>Free:</b> <code>{free_disk}</code>",
        f"╰ <b>Active Tasks:</b> <code>{len(tasks)}</code>",
    ]
    if tasks:
        lines.extend(["", "<b>Active Task Details</b>", "────────────────────────"])
        for index, task in enumerate(tasks[:10], 1):
            name = html.escape(str(task.get("file_name") or "Preparing task"))
            stage = html.escape(str(task.get("stage") or "Initializing"))
            user = task.get("user_mention", "User")
            lines.append(
                f"{index}. <code>{name[:100]}</code>\n"
                f"├ Stage: {stage}\n"
                f"├ Engine: {html.escape(task_engine_label(task))}\n"
                f"├ Progress: <code>{float(task.get('pct') or 0):.1f}%</code>\n"
                f"└ User: {user}"
            )
        if len(tasks) > 10:
            lines.append(f"\n...and {len(tasks) - 10} more active task(s).")
    return "\n".join(lines)


def load_system_stats_handlers():
    bot = ZxClient.bot
    suffix = ZxConfig.CMD_SUFFIX

    @bot.on_message(filters.command([f"stats{suffix}"]))
    async def stats_cmd(_, message):
        if not is_authorized(message):
            return await message.reply_text("◈ <b>Unauthorized User / Chat</b>")
        await message.reply_text(
            "◈ <b>ZxZone Statistics</b>\n"
            "────────────────────────\n"
            "Select a section below:",
            reply_markup=_stats_keyboard(),
        )

    @bot.on_callback_query(filters.regex(r"^zx_stats_(pkgs|limits)$"))
    async def stats_callback(_, query):
        if query.data == "zx_stats_pkgs":
            text = package_stats_text()
        else:
            text = task_limits_text(ZxConfig)
        await query.message.edit_text(
            text,
            reply_markup=InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("Back", callback_data="zx_stats_home"),
                    InlineKeyboardButton("Close", callback_data="zx_stats_close"),
                ]
            ]),
        )
        await query.answer()

    @bot.on_callback_query(filters.regex(r"^zx_stats_home$"))
    async def stats_home_callback(_, query):
        await query.message.edit_text(
            "◈ <b>ZxZone Statistics</b>\n"
            "────────────────────────\n"
            "Select a section below:",
            reply_markup=_stats_keyboard(),
        )
        await query.answer()

    @bot.on_callback_query(filters.regex(r"^zx_stats_close$"))
    async def stats_close_callback(_, query):
        await query.message.delete()
        await query.answer()

    @bot.on_message(filters.command([f"status{suffix}", "s"]))
    async def status_cmd(_, message):
        if not is_authorized(message):
            return await message.reply_text("◈ <b>Unauthorized User / Chat</b>")
        if status_manager.chat_tasks(message.chat.id):
            await status_manager.show(message.chat.id, message)
            return

        status_message = await message.reply_text(
            _system_status_text(message.chat.id), disable_web_page_preview=True
        )

        async def delete_idle_status():
            await asyncio.sleep(10)
            try:
                await status_message.delete()
            except Exception:
                pass

        asyncio.create_task(delete_idle_status())
