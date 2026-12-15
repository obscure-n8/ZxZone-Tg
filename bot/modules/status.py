"""Status buttons and /cancel_<gid> for every kind of task."""
import asyncio
import re
import secrets
import shutil
import time

from wzgram import filters
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton

from bot.core.config_manager import ZxConfig
from bot.core.zx_client import ZxClient
from bot.helper.status import status_manager
from bot.helper.security.security import is_owner
from bot.helper.services.qbt_manager import QBT
from bot.helper.uploaders.upload_utils import safe_name

CANCEL_ALL_PENDING = {}


def _can_cancel_all(user_id: int) -> bool:
    configured = ZxConfig.SUDO_USERS
    values = configured if isinstance(configured, (list, tuple, set)) else re.findall(r"-?\d+", str(configured))
    sudo_users = {int(value) for value in values if str(value).lstrip("-").isdigit()}
    return is_owner(user_id) or user_id in sudo_users


async def cancel_task(gid: str, *, notify: bool = True) -> bool:
    task = status_manager.TASKS.get(gid)
    if not task:
        return False
    task["cancelled"] = True

    torrent_hash = task.get("torrent_hash")
    if torrent_hash and QBT.client:
        try:
            await asyncio.to_thread(
                QBT.client.torrents_delete, torrent_hashes=torrent_hash, delete_files=True
            )
        except Exception:
            pass

    runner = task.get("runner")
    if runner and not runner.done():
        runner.cancel()
    elif task.get("folder"):
        shutil.rmtree(task["folder"], ignore_errors=True)

    await status_manager.remove(gid)  # leaves the list immediately
    if notify:
        try:
            await task["source_message"].reply_text(
                f"◈  Name   : <code>{safe_name(task.get('file_name'))}</code>\n"
                "────────────────────────\n"
                f"├ GID    : <code>{gid}</code>\n"
                "├ Stage  : Removed from Status\n"
                f"└ User   : {task.get('user_mention', 'User')}"
            )
        except Exception:
            pass
    return True


def load_status_handlers():
    bot = ZxClient.bot

    @bot.on_callback_query(filters.regex(r"^zx_status_(prev|next|refresh|page)$"))
    async def status_callback(_, query):
        action = query.data.rsplit("_", 1)[1]
        step = {"prev": -1, "next": 1}.get(action, 0)
        result = await status_manager.change_page(query.message, step)
        if result is None:
            return await query.answer("This status message is no longer active.", show_alert=True)
        page, pages = result
        await query.answer("Status refreshed!" if action == "refresh" else f"Page {page + 1}/{pages}")

    @bot.on_message(filters.regex(r"^/cancel_([a-zA-Z0-9]+)"))
    async def cancel_gid_cmd(_, message):
        gid = message.matches[0].group(1)
        if await cancel_task(gid):
            try:
                await message.delete()
            except Exception:
                pass
        else:
            await message.reply_text(
                "◈ <b>ZxZone System Notice</b>\n"
                "────────────────────────\n"
                f"└ Task <code>{gid}</code> is already finished or stopped."
            )

    @bot.on_message(filters.command([f"cancelall{ZxConfig.CMD_SUFFIX}"]))
    async def cancel_all_cmd(_, message):
        if not message.from_user or not _can_cancel_all(message.from_user.id):
            return
        if not status_manager.TASKS:
            reply = await message.reply_text("There are no active tasks found.")

            async def delete_no_tasks():
                await asyncio.sleep(10)
                try:
                    await reply.delete()
                except Exception:
                    pass

            asyncio.create_task(delete_no_tasks())
            return

        uid = message.from_user.id
        token = secrets.token_hex(4)
        CANCEL_ALL_PENDING[token] = (uid, time.monotonic())
        await message.reply_text(
            "Are you sure you want to cancel all active tasks?",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("Yes", callback_data=f"zx_cancelall_yes_{uid}_{token}"),
                InlineKeyboardButton("Close", callback_data=f"zx_cancelall_close_{uid}_{token}"),
            ]]),
        )

    @bot.on_callback_query(filters.regex(r"^zx_cancelall_(yes|close)_"))
    async def cancel_all_callback(_, query):
        if not _can_cancel_all(query.from_user.id):
            return await query.answer("Owner or sudo users only.", show_alert=True)
        action, raw_uid, token = query.data.split("_")[2:]
        uid = int(raw_uid)
        pending = CANCEL_ALL_PENDING.get(token)
        if (
            uid != query.from_user.id
            or not pending
            or pending[0] != uid
            or time.monotonic() - pending[1] > 600
        ):
            return await query.answer("This confirmation is no longer active.", show_alert=True)
        CANCEL_ALL_PENDING.pop(token, None)
        if action == "close":
            await query.message.delete()
            return await query.answer("Closed.")

        active = list(status_manager.TASKS.items())
        if not active:
            await query.message.edit_text("There are no active tasks found.")
            return await query.answer()

        runners = {
            task.get("runner") for _, task in active
            if task.get("runner") and not task["runner"].done()
        }
        results = await asyncio.gather(
            *(cancel_task(gid, notify=False) for gid, _ in active),
            return_exceptions=True,
        )
        if runners:
            await asyncio.gather(*runners, return_exceptions=True)
        cancelled_count = sum(result is True for result in results)
        await query.message.edit_text(
            f"All {cancelled_count} active task(s) have been cancelled."
        )
        await query.answer("Tasks cancelled.")
