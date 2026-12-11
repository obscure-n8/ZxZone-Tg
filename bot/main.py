import asyncio
from uvloop import install

install()

from wzgram.types import BotCommand
from bot import LOGGER
from bot.core.config_manager import ZxConfig
from bot.core.zx_client import ZxClient
from bot.modules.basic import load_basic_handlers
from bot.modules.direct_leech import load_leech_handlers

async def register_menu_commands():
    suffix = ZxConfig.CMD_SUFFIX
    commands = [
        BotCommand(f"start{suffix}", "Start ZxZone Engine"),
        BotCommand(f"help{suffix}", "Show available commands"),
        BotCommand(f"ping{suffix}", "Check server latency"),
        BotCommand(f"leech{suffix}", "Leech direct link to Telegram"),
    ]
    await ZxClient.bot.set_bot_commands(commands)
    LOGGER.info("Telegram Menu Commands updated!")

async def main():
    ZxConfig.load()
    await ZxClient.start_clients()
    load_basic_handlers()
    load_leech_handlers()
    await register_menu_commands()
    LOGGER.info("ZxZone Engine is fully operational!")
    await asyncio.Event().wait()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        LOGGER.info("Shutting down ZxZone...")
