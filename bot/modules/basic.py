import asyncio
from time import time
from wzgram import filters
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton
from bot import bot_start_time
from bot.core.config_manager import ZxConfig
from bot.core.zx_client import ZxClient
from bot.helper.security.security import is_authorized

def load_basic_handlers():
    bot = ZxClient.bot
    suffix = ZxConfig.CMD_SUFFIX

    @bot.on_message(filters.command([f"start{suffix}"]))
    async def start_cmd(_, message):
        buttons = []
        row = []
        if ZxConfig.UPDATES_CHANNEL_URL:
            row.append(InlineKeyboardButton("Updates", url=ZxConfig.UPDATES_CHANNEL_URL))
        if ZxConfig.SUPPORT_GROUP_URL:
            row.append(InlineKeyboardButton("Support", url=ZxConfig.SUPPORT_GROUP_URL))
        if row:
            buttons.append(row)

        user_mention = message.from_user.mention if message.from_user else "User"
        text = (
            "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗖𝗹𝗼𝘂𝗱 𝗘𝗻𝗴𝗶𝗻𝗲</b>\n"
            "────────────────────────\n"
            f"┌ User   : {user_mention}\n"
            "├ Status : Online & Operational\n"
            "├ Engine : Direct | yt-dlp | qBittorrent\n"
            f"└ Help   : Send /help{suffix} for commands"
        )
        await message.reply_text(
            text,
            reply_markup=InlineKeyboardMarkup(buttons) if buttons else None,
            disable_web_page_preview=True,
        )

    @bot.on_message(filters.command([f"help{suffix}"]))
    async def help_cmd(_, message):
        if not is_authorized(message):
            return await message.reply_text("◈ <b>Unauthorized User / Chat</b>")
        text = (
            "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗖𝗼𝗺𝗺𝗮𝗻𝗱 𝗚𝘂𝗶𝗱𝗲</b>\n"
            "────────────────────────\n"
            f"┌ /start{suffix} : Check bot status\n"
            f"├ /ping{suffix}  : Check server latency\n"
            f"├ /stats{suffix} : Package versions & task limits\n"
            f"├ /status{suffix} (/s): Server resources & active tasks\n"
            f"├ /leech{suffix} (/l) : Send links or replied Telegram media to Telegram\n"
            f"├ /mirror{suffix} (/m) : Upload links or replied media to Google Drive\n"
            f"├ /clink{suffix} : Upload links or replied media to enabled cloud hosts\n"
            f"├ /ytdlleech{suffix} (/yl) : Download videos/playlists with quality selection\n"
            f"├ /qbleech{suffix} (/ql) : Download torrent/magnet via qBittorrent\n"
            f"├ /qbmirror{suffix} (/qm) : Mirror torrent/magnet to Google Drive\n"
            f"├ /mediainfo{suffix} (/mi) : Generate a Telegraph MediaInfo report\n"
            f"├ /cancelall{suffix} : Cancel all active tasks (owner/sudo only)\n"
            f"├ /usetting{suffix} (/us) : User preferences, files, Drive ID and Tools (Convert)\n"
            f"├ /bsetting{suffix} (/bs) : Owner settings and shared files\n"
            f"├ /auth{suffix} (/a) : Authorize a user or current chat (owner/sudo only)\n"
            f"├ /unauth{suffix} (/ua) : Remove authorization (owner/sudo only)\n"
            f"├ /addadmin{suffix} (/an) : Add an admin (owner/sudo only)\n"
            f"└ /rmadmin{suffix} (/rm) : Remove an admin (owner/sudo only)\n\n"
            "<b>Transfer flags</b>\n"
            "• <code>-n name</code> rename output\n"
            "• <code>-z [password]</code> archive before upload\n"
            "• <code>-e [password]</code> extract archives before upload\n"
            "• <code>-i count</code> process sequential items from multiline/replied links\n"
            "• <code>-s</code> open interactive selection; single videos prefer streamable media\n"
            "• <code>-H 'Header: value'</code> custom HTTP request header\n\n"
            "<b>Sources and hosts</b>\n"
            "Direct source resolvers support Pixeldrain, Gofile, MediaFire, VikingFile, Mega and Google Drive links.\n"
            "Open <code>/usetting → Tools (Convert)</code> to enable Gofile, PixelDrain, BuzzHeavier, "
            "DevUploads, VikingFile or StreamWish and add each host credential. Then use "
            "<code>/clink URL</code> or reply to Telegram media with <code>/clink</code>."
        )
        await message.reply_text(text)

    @bot.on_message(filters.command([f"ping{suffix}"]))
    async def ping_cmd(_, message):
        if not is_authorized(message):
            return await message.reply_text("◈ <b>Unauthorized User / Chat</b>")
        t1 = time()
        msg = await message.reply_text("Checking latency...")
        t2 = time()
        ms = round((t2 - t1) * 1000, 2)
        text = (
            "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗦𝘆𝘀𝘁𝗲𝗺 𝗣𝗶𝗻𝗴</b>\n"
            "────────────────────────\n"
            f"┌ Latency : <code>{ms} ms</code>\n"
            f"└ Uptime  : <code>{round(time() - bot_start_time)}s</code>"
        )
        await msg.edit_text(text)

        async def delete_ping_messages():
            await asyncio.sleep(10)
            for sent in (msg, message):
                try:
                    await sent.delete()
                except Exception:
                    pass

        asyncio.create_task(delete_ping_messages())
