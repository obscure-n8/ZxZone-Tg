import asyncio
from time import time
from uvloop import install

install()

from wzgram import filters
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton
from bot import LOGGER, bot_start_time
from bot.core.config_manager import ZxConfig
from bot.core.zx_client import ZxClient


def register_base_handlers():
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

        text = (
            "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗖𝗹𝗼𝘂𝗱 𝗘𝗻𝗴𝗶𝗻𝗲</b>\n"
            "────────────────────────\n"
            "┌ Status : Online & Ready\n"
            "├ Engine : Aria2c | qBittorrent | YT-DLP\n"
            "└ Usage  : Send /help to see commands"
        )
        await message.reply_text(
            text,
            reply_markup=InlineKeyboardMarkup(buttons) if buttons else None,
            disable_web_page_preview=True,
        )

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


async def main():
    ZxConfig.load()
    await ZxClient.start_clients()
    register_base_handlers()
    LOGGER.info("ZxZone Engine is fully operational!")
    await asyncio.Event().wait()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        LOGGER.info("Shutting down ZxZone...")
