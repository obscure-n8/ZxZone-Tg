import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    API_ID = int(os.getenv("API_ID", 0))
    API_HASH = os.getenv("API_HASH", "")
    BOT_TOKEN = os.getenv("BOT_TOKEN", "")
    OWNER_ID = int(os.getenv("OWNER_ID", 0))

    MONGO_URI = os.getenv("MONGO_URI", "")
    DATABASE_NAME = os.getenv("DATABASE_NAME", "mirror_leech_bot")

    SESSION_STRING = os.getenv("SESSION_STRING", "")

    DEPLOY_MODE = os.getenv("DEPLOY_MODE", "vps").lower()

    DOWNLOAD_DIR = os.getenv(
        "DOWNLOAD_DIR",
        "/tmp/downloads" if DEPLOY_MODE == "heroku" else "./downloads",
    )
    DEFAULT_SPLIT_SIZE = int(os.getenv("DEFAULT_SPLIT_SIZE", 2 * 1024 * 1024 * 1024))
    MAX_CONCURRENT_TASKS = int(os.getenv("MAX_CONCURRENT_TASKS", 3))
    DEFAULT_UPLOAD_ENGINE = os.getenv("DEFAULT_UPLOAD_ENGINE", "telegram")

    PORT = int(os.getenv("PORT", 8080))

    @classmethod
    def validate(cls):
        missing = [
            key for key in ("API_ID", "API_HASH", "BOT_TOKEN", "OWNER_ID")
            if not getattr(cls, key)
        ]
        if missing:
            raise ValueError(f"unecessary config: {', '.join(missing)}")
        return True
