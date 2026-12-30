import json
import os
import sqlite3
from contextlib import closing

from pymongo import MongoClient
from bot import LOGGER
from bot.core.config_manager import ZxConfig
from bot.helper.files.user_files import USER_FILES_DIR

USER_SETTINGS_DB_PATH = os.path.join(USER_FILES_DIR, "user_settings.sqlite3")


def _local_user_db():
    os.makedirs(os.path.dirname(USER_SETTINGS_DB_PATH), exist_ok=True)
    connection = sqlite3.connect(USER_SETTINGS_DB_PATH, timeout=30)
    connection.execute("PRAGMA busy_timeout = 30000")
    connection.execute(
        "CREATE TABLE IF NOT EXISTS user_settings "
        "(user_id INTEGER PRIMARY KEY, data TEXT NOT NULL)"
    )
    connection.commit()
    return connection


class DbManager:
    client = None
    db = None

    @classmethod
    def connect(cls):
        if not ZxConfig.MONGO_URI:
            LOGGER.info(
                "MONGO_URI not provided; user settings will be stored in local SQLite."
            )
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
        if cls.db is not None:
            return cls.db.users.find_one({"_id": user_id}) or {}
        with closing(_local_user_db()) as connection:
            row = connection.execute(
                "SELECT data FROM user_settings WHERE user_id = ?", (user_id,)
            ).fetchone()
        return json.loads(row[0]) if row else {}

    @classmethod
    def update_user_data(cls, user_id: int, data: dict):
        if cls.db is not None:
            cls.db.users.update_one({"_id": user_id}, {"$set": data}, upsert=True)
            return
        with closing(_local_user_db()) as connection, connection:
            row = connection.execute(
                "SELECT data FROM user_settings WHERE user_id = ?", (user_id,)
            ).fetchone()
            current = json.loads(row[0]) if row else {}
            current.update(data)
            connection.execute(
                "INSERT INTO user_settings (user_id, data) VALUES (?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET data = excluded.data",
                (user_id, json.dumps(current)),
            )

    @classmethod
    def reset_user_data(cls, user_id: int):
        if cls.db is not None:
            cls.db.users.delete_one({"_id": user_id})
            return
        with closing(_local_user_db()) as connection, connection:
            connection.execute(
                "DELETE FROM user_settings WHERE user_id = ?", (user_id,)
            )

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
