from pymongo import MongoClient
from bot import LOGGER
from bot.core.config_manager import ZxConfig

class DbManager:
    client = None
    db = None

    @classmethod
    def connect(cls):
        if not ZxConfig.MONGO_URI:
            LOGGER.warning("MONGO_URI not provided! Settings will not persist across restarts.")
            return
        try:
            cls.client = MongoClient(ZxConfig.MONGO_URI)
            cls.db = cls.client["ZxZoneBot"]
            LOGGER.info("Connected to MongoDB successfully!")
        except Exception as e:
            LOGGER.error(f"MongoDB Connection Error: {e}")
            cls.db = None

    # --- User Settings (/usetting) ---
    @classmethod
    def get_user_data(cls, user_id: int) -> dict:
        if cls.db is None:
            return {}
        return cls.db.users.find_one({"_id": user_id}) or {}

    @classmethod
    def update_user_data(cls, user_id: int, data: dict):
        if cls.db is None:
            return
        cls.db.users.update_one({"_id": user_id}, {"$set": data}, upsert=True)

    @classmethod
    def reset_user_data(cls, user_id: int):
        if cls.db is None:
            return
        cls.db.users.delete_one({"_id": user_id})

    # --- Bot Live Settings (/bsetting) ---
    @classmethod
    def get_bot_config(cls) -> dict:
        if cls.db is None:
            return {}
        return cls.db.bot_settings.find_one({"_id": "global_config"}) or {}

    @classmethod
    def update_bot_config(cls, key: str, value):
        if cls.db is None:
            return
        cls.db.bot_settings.update_one(
            {"_id": "global_config"},
            {"$set": {key: value}},
            upsert=True
        )

    @classmethod
    def load_saved_bot_config(cls):
        """Loads saved overrides from MongoDB into ZxConfig on startup."""
        saved = cls.get_bot_config()
        for key, value in saved.items():
            if key != "_id" and hasattr(ZxConfig, key):
                ZxConfig.set(key, value)
        if saved:
            LOGGER.info(f"Loaded {len(saved) - 1} live settings from MongoDB.")
