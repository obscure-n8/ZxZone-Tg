import os
import importlib
from ast import literal_eval
from bot import LOGGER


class ZxConfig:
    # Core Credentials
    API_ID = 0
    API_HASH = ""
    BOT_TOKEN = ""
    OWNER_ID = 0
    SUDO_USERS = ""
    MONGO_URI = ""

    # Access & Session
    SESSION_STRING = ""
    CMD_SUFFIX = ""
    ALLOWED_GROUPS = ""
    AUTHORIZED_CHATS = ""
    AUTHORIZED_USERS = ""
    ADMIN_USERS = ""

    # Storage & Cloud Engine
    CLOUD_FOLDER_ID = ""
    DIRECT_INDEX_URL = ""
    GDRIVE_ID = ""
    INDEX_URL = ""
    TEAM_DRIVE_MODE = False
    PREVENT_DUPLICATES = False
    SERVICE_ACCOUNT_MODE = False
    RCLONE_DEST = ""
    RCLONE_ARGS = ""
        
    # System & Storage Protection
    MIN_FREE_DISK_GB = 5


    # Leech & Media Customization
    BOT_PM = True
    EL_CHANNEL = ""
    USER_TRANSMISSION = False
    UPLOAD_AS_MEDIA = True
    DEFAULT_SPLIT_SIZE = 2097152000  # 2000 MiB = 1.95 GB, the Telegram bot limit
    EQUAL_PARTS = False
    ALBUM_MODE = False
    FILE_PREFIX = ""
    FILE_SUFFIX = ""
    CUSTOM_THUMB_GRID = ""

    # Task & Queue Control
    MAX_CONCURRENT_TASKS = 0
    STATUS_PAGE_LIMIT = 4
    USER_MAX_TASKS = 0
    BOT_TASKS_LIMIT = 0
    GLOBAL_QUEUE = 0
    DL_QUEUE = 0
    UL_QUEUE = 0
    TORRENT_DEAD_TIMEOUT = 0

    # Transfer Limits (GB)
    YTDLP_LIMIT = 0
    ARCHIVE_LIMIT = 0
    EXTRACT_LIMIT = 0
    UPHOSTERS_LIMIT = 0
    DIRECT_LIMIT = 0
    TORRENT_LIMIT = 0
    CLOUD_LIMIT = 0
    MEGA_LIMIT = 0
    PIXELDRAIN_LIMIT = 0
    GOFILE_LIMIT = 0

    # Hosting & Streaming APIs
    GOFILE_TOKEN = ""
    FILELION_API = ""
    STREAMWISH_API = ""
    PIXELDRAIN_API = ""
    BUZZHEAVIER_API = ""
    STREAMTAPE_API = ""
    DOODSTREAM_API = ""
    REAL_DEBRID_API = ""
    ALLDEBRID_API = ""
    UPTOBOX_TOKEN = ""

    # Web Server & Auto-Sync
    SERVER_URL = ""
    SERVER_PORT = 80
    WEB_AUTH_PIN = False
    SYNC_REPO_URL = ""
    SYNC_BRANCH = "main"

    # Access Gate & Monetization
    FORCE_SUB_CHANNEL = ""
    VERIFY_TOKEN_ENABLED = False
    TOKEN_EXPIRY_HOURS = 0
    SHORTENER_DOMAIN = ""
    SHORTENER_API_KEY = ""

    # Logging & Monitoring
    BOT_LOG_CHANNEL = ""
    USER_ACTIVITY_LOGS = False
    STATUS_REFRESH_SEC = 5
    AUTO_CLEAN_MSG_SEC = 0

    # Automated Feeds & Search
    RSS_INTERVAL_SEC = 600
    RSS_TARGET_CHAT = ""
    TORRENT_SEARCH_API = ""
    MAX_SEARCH_RESULTS = 10

    # Custom UI & Branding
    BOT_HEADER_TEXT = "ZxZone Cloud Engine"
    BOT_FOOTER_TEXT = ""
    CUSTOM_START_PIC = ""
    SUPPORT_GROUP_URL = ""
    UPDATES_CHANNEL_URL = ""

    # External Engines & Clients
    JD_ACCOUNT_EMAIL = ""
    JD_ACCOUNT_PASS = ""
    MEGA_EMAIL = ""
    MEGA_PASSWORD = ""

    # Feature Toggles & Restrictions
    DISABLE_TORRENTS = False
    DISABLE_LEECH = False
    DISABLE_MIRROR = False
    DISABLE_YTDLP = False
    DISABLE_CLONE = False
    DISABLE_MULTI_TASKS = False
    DISABLE_BULK_TASKS = False
    DISABLE_SEEDING = False
    DISABLE_DRIVE_LINK = False
    DISABLE_INDEX_LINK = False

    @classmethod
    def load(cls):
        try:
            settings = importlib.import_module("config")
            LOGGER.info("Loaded configuration from config.py")
        except ModuleNotFoundError:
            settings = None
            LOGGER.info("config.py not found, loading from environment variables...")

        for attr in dir(cls):
            if attr.isupper() and not attr.startswith("_"):
                default_val = getattr(cls, attr)
                val = getattr(settings, attr, None) if settings else None

                if val is None:
                    env_val = os.environ.get(attr)
                    if env_val is not None and env_val != "":
                        try:
                            if isinstance(default_val, bool):
                                val = env_val.lower() in ("true", "1", "yes")
                            elif isinstance(default_val, int):
                                val = int(env_val)
                            elif isinstance(default_val, float):
                                val = float(env_val)
                            else:
                                val = env_val
                        except Exception:
                            val = default_val
                    else:
                        val = default_val

                setattr(cls, attr, val)

        if not cls.BOT_TOKEN or not cls.API_ID or not cls.API_HASH:
            raise SystemExit("CRITICAL: BOT_TOKEN, API_ID, and API_HASH must be provided!")

    @classmethod
    def get(cls, key, default=None):
        return getattr(cls, key, default)

    @classmethod
    def set(cls, key, value):
        if hasattr(cls, key):
            setattr(cls, key, value)
