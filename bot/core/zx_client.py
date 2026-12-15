from wzgram import Client, enums
from bot import LOGGER
from bot.core.config_manager import ZxConfig


class ZxClient:
    bot = None
    user = None
    IS_PREMIUM_USER = False
    MAX_SPLIT_SIZE = 2097152000  # 2000 MiB = 1.95 GB (Telegram bot limit)

    @classmethod
    async def start_clients(cls):
        LOGGER.info("Starting ZxZone Bot Client...")
        cls.bot = Client(
            name="ZxZoneBot",
            api_id=ZxConfig.API_ID,
            api_hash=ZxConfig.API_HASH,
            bot_token=ZxConfig.BOT_TOKEN,
            parse_mode=enums.ParseMode.HTML,
            workers=100,
        )
        await cls.bot.start()
        me = await cls.bot.get_me()
        LOGGER.info(f"ZxZone Bot Started as @{me.username} [{me.id}]")

        if ZxConfig.SESSION_STRING:
            try:
                LOGGER.info("Starting ZxZone User Session...")
                cls.user = Client(
                    name="ZxZoneUser",
                    api_id=ZxConfig.API_ID,
                    api_hash=ZxConfig.API_HASH,
                    session_string=ZxConfig.SESSION_STRING,
                    parse_mode=enums.ParseMode.HTML,
                    no_updates=True,
                )
                await cls.user.start()
                user_me = await cls.user.get_me()
                cls.IS_PREMIUM_USER = bool(user_me.is_premium)
                if cls.IS_PREMIUM_USER:
                    cls.MAX_SPLIT_SIZE = 4194304000  # 4000 MiB = 3.91 GB (Premium limit)
                LOGGER.info(
                    f"User Session Started: {user_me.first_name} (Premium: {cls.IS_PREMIUM_USER})"
                )
            except Exception as e:
                LOGGER.error(f"Failed to start User Session: {e}")
                cls.user = None

    @classmethod
    async def stop_clients(cls):
        if cls.bot:
            await cls.bot.stop()
        if cls.user:
            await cls.user.stop()
        LOGGER.info("ZxZone Clients Stopped.")
