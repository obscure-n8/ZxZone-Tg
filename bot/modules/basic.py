from time import time
from wzgram import filters
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton
from bot import bot_start_time
from bot.core.config_manager import ZxConfig
from bot.core.zx_client import ZxClient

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
        text = (
            "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗖𝗼𝗺𝗺𝗮𝗻𝗱 𝗚𝘂𝗶𝗱𝗲</b>\n"
            "────────────────────────\n"
            f"┌ /start{suffix} : Check bot status\n"
            f"├ /ping{suffix}  : Check server latency\n"
            f"├ /stats{suffix} : Package versions & task limits\n"
            f"├ /status{suffix}: Server resources & active tasks\n"
            f"├ /leech{suffix} (/l) : Leech a link or Telegram media\n"
            "│   Flags: -n name | -z [password] | -e [password]\n"
            f"├ /ytdlleech{suffix} (/yt) : Leech video with quality selection\n"
            f"├ /qbleech{suffix} (/ql) : Leech torrent/magnet via qBittorrent\n"
            f"├ /usetting{suffix} (/us) : User settings\n"
            f"└ /bsetting{suffix} (/bs) : Owner settings"
        )
        await message.reply_text(text)

    @bot.on_message(filters.command([f"ping{suffix}"]))
    async def ping_cmd(_, message):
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
