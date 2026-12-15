"""Status buttons and /cancel_<gid> for every kind of task."""
import asyncio

from wzgram import filters

from bot.core.zx_client import ZxClient
from bot.helper import status_manager
from bot.helper.qbt_manager import QBT
from bot.helper.upload_utils import safe_name


async def cancel_task(gid: str) -> bool:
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

    await status_manager.remove(gid)  # leaves the list immediately
    try:
        await task["source_message"].reply_text(
            "◈ <b>ZxZone Task Cancelled</b>\n"
            "────────────────────────\n"
            f"┌ Name   : <code>{safe_name(task.get('file_name'))}</code>\n"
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
