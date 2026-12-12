import asyncio
from uvloop import install

install()

from wzgram.types import BotCommand
from bot import LOGGER
from bot.core.config_manager import ZxConfig
from bot.core.db_manager import DbManager
from bot.core.zx_client import ZxClient
from bot.modules.basic import load_basic_handlers
from bot.modules.direct_leech import load_leech_handlers
from bot.modules.advanced_leech import load_advanced_leech_handlers
from bot.modules.user_settings import load_usetting_handlers
from bot.modules.bot_settings import load_bsetting_handlers

async def register_menu_commands():
    suffix = ZxConfig.CMD_SUFFIX
    commands = [
        BotCommand(f"start{suffix}", "Start ZxZone Engine"),
        BotCommand(f"help{suffix}", "Show available commands"),
        BotCommand(f"ping{suffix}", "Check server latency"),
        BotCommand(f"leech{suffix}", "Leech direct link to Telegram"),
        BotCommand("l", "Shortcut for /leech"),
        BotCommand(f"ytdlleech{suffix}", "Leech M3U8/video via yt-dlp"),
        BotCommand("yt", "Shortcut for /ytdlleech"),
        BotCommand(f"qbleech{suffix}", "Leech torrent/magnet via qBittorrent"),
        BotCommand("ql", "Shortcut for /qbleech"),
        BotCommand(f"usetting{suffix}", "User preferences & thumbnail"),
        BotCommand("us", "Shortcut for /usetting"),
        BotCommand(f"bsetting{suffix}", "Owner live bot settings"),
        BotCommand("bs", "Shortcut for /bsetting"),
        BotCommand(f"auth{suffix}", "Authorize user or group"),
        BotCommand(f"unauth{suffix}", "Unauthorize user or group"),
        BotCommand(f"addadmin{suffix}", "Promote user to admin"),
        BotCommand(f"rmadmin{suffix}", "Demote admin user"),
        BotCommand(f"log{suffix}", "Get system log file"),
    ]
    await ZxClient.bot.set_bot_commands(commands)
    LOGGER.info("Telegram Menu Commands updated!")

async def main():
    ZxConfig.load()
    DbManager.connect()
    DbManager.load_saved_bot_config()
    await ZxClient.start_clients()

    load_basic_handlers()
    load_leech_handlers()
    load_advanced_leech_handlers()
    load_usetting_handlers()
    load_bsetting_handlers()

    await register_menu_commands()
    LOGGER.info("ZxZone Engine is fully operational!")
    await asyncio.Event().wait()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        LOGGER.info("Shutting down ZxZone...")
