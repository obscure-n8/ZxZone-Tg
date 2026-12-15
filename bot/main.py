import asyncio
from uvloop import install

install()

from wzgram.types import (
    BotCommand,
    BotCommandScopeAllChatAdministrators,
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeDefault,
)
from bot import LOGGER
from bot.core.config_manager import ZxConfig
from bot.core.db_manager import DbManager
from bot.core.zx_client import ZxClient
from bot.modules.basic import load_basic_handlers
from bot.modules.status import load_status_handlers
from bot.modules.system_stats import load_system_stats_handlers
from bot.modules.direct_leech import load_leech_handlers
from bot.modules.advanced_leech import load_advanced_leech_handlers
from bot.modules.mediainfo import load_mediainfo_handlers
from bot.modules.user_settings import load_usetting_handlers
from bot.modules.bot_settings import load_bsetting_handlers

async def clear_stale_menu_commands():
    # Telegram keeps a separate list per scope and language, and these take
    # priority over the default list, so old alias entries can survive there.
    scopes = (
        BotCommandScopeDefault(),
        BotCommandScopeAllPrivateChats(),
        BotCommandScopeAllGroupChats(),
        BotCommandScopeAllChatAdministrators(),
    )
    for scope in scopes:
        for language_code in ("", "en"):
            # The default list without a language is overwritten by set_bot_commands.
            if isinstance(scope, BotCommandScopeDefault) and not language_code:
                continue
            try:
                await ZxClient.bot.delete_bot_commands(scope=scope, language_code=language_code)
            except Exception as e:
                LOGGER.warning(f"Could not clear old menu commands: {e}")

async def register_menu_commands():
    suffix = ZxConfig.CMD_SUFFIX
    commands = [
        BotCommand(f"start{suffix}", "Start ZxZone Engine"),
        BotCommand(f"help{suffix}", "Show available commands"),
        BotCommand(f"ping{suffix}", "Check server latency"),
        BotCommand(f"stats{suffix}", "Installed packages and task limits"),
        BotCommand(f"status{suffix}", "Server status and active tasks"),
        BotCommand(f"leech{suffix}", "Leech direct link to Telegram"),
        BotCommand(f"mirror{suffix}", "Mirror files to Google Drive"),
        BotCommand(f"clink{suffix}", "Generate cloud hosting links"),
        BotCommand(f"ytdlleech{suffix}", "Leech M3U8/video via yt-dlp"),
        BotCommand(f"qbleech{suffix}", "Leech torrent/magnet via qBittorrent"),
        BotCommand(f"qbmirror{suffix}", "Mirror torrent/magnet to Google Drive"),
        BotCommand(f"mediainfo{suffix}", "Generate a MediaInfo report"),
        BotCommand(f"usetting{suffix}", "User preferences & thumbnail"),
        BotCommand(f"bsetting{suffix}", "Owner live bot settings"),
        BotCommand(f"auth{suffix}", "Authorize user or group"),
        BotCommand(f"unauth{suffix}", "Unauthorize user or group"),
        BotCommand(f"addadmin{suffix}", "Promote user to admin"),
        BotCommand(f"rmadmin{suffix}", "Demote admin user"),
        BotCommand(f"log{suffix}", "Get system log file"),
    ]
    await clear_stale_menu_commands()
    await ZxClient.bot.set_bot_commands(commands)
    LOGGER.info("Telegram Menu Commands updated!")

async def main():
    ZxConfig.load()
    DbManager.connect()
    DbManager.load_saved_bot_config()
    await ZxClient.start_clients()

    load_basic_handlers()
    load_status_handlers()
    load_system_stats_handlers()
    load_leech_handlers()
    load_advanced_leech_handlers()
    load_mediainfo_handlers()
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
